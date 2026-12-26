#include "single_instance.h"

#include <cstddef>
#include <cstdint>
#include <cstring>
#include <string_view>
#include <system_error>
#include <utility>

#include <poll.h>
#include <sys/eventfd.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

namespace ito {
namespace {

constexpr std::string_view kShow = "show", kShown = "shown";
constexpr int kAnswerMs = 3000;

struct Address {
    sockaddr_un un{};
    socklen_t size = 0;
    explicit Address(const std::string& name) {
        un.sun_family = AF_UNIX;
        std::memcpy(un.sun_path + 1, name.data(), name.size());  // the leading zero makes it abstract: no file is left behind
        size = static_cast<socklen_t>(offsetof(sockaddr_un, sun_path) + 1 + name.size());
    }
    const sockaddr* get() const { return reinterpret_cast<const sockaddr*>(&un); }
};

bool OwnUser(int socket) {
    ucred peer{};
    socklen_t size = sizeof peer;
    return getsockopt(socket, SOL_SOCKET, SO_PEERCRED, &peer, &size) == 0 && peer.uid == getuid();
}

std::string Receive(int socket) {
    pollfd waiting{socket, POLLIN, 0};
    char text[16];
    const ssize_t size = poll(&waiting, 1, kAnswerMs) == 1 ? recv(socket, text, sizeof text, 0) : -1;
    return size > 0 ? std::string(text, static_cast<size_t>(size)) : std::string();
}

}  // namespace

SingleInstance::SingleInstance(const std::filesystem::path& folder) {
    std::error_code ignored;
    std::uint64_t hash = 1469598103934665603ULL;
    const std::string path = std::filesystem::weakly_canonical(folder, ignored).string();
    for (const char c : path) hash = (hash ^ static_cast<unsigned char>(c)) * 1099511628211ULL;
    name_ = "it-takes-one-launcher-" + std::to_string(getuid()) + "-" + std::to_string(hash);
}

bool SingleInstance::Listen() {
    const Address address(name_);
    listener_ = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0);
    if (listener_ >= 0 && bind(listener_, address.get(), address.size) == 0 && listen(listener_, 4) == 0) return true;
    if (listener_ >= 0) close(std::exchange(listener_, -1));
    return false;
}

bool SingleInstance::AskOther() {
    const Address address(name_);
    const int other = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0);
    if (other < 0) return false;
    const bool shown = connect(other, address.get(), address.size) == 0 && OwnUser(other) && send(other, kShow.data(), kShow.size(), MSG_NOSIGNAL) > 0 && Receive(other) == kShown;
    close(other);
    return shown;
}

SingleInstance::Start SingleInstance::Begin(std::chrono::milliseconds patience) {
    const auto until = std::chrono::steady_clock::now() + patience;
    for (;;) {
        if (Listen()) {
            stop_ = eventfd(0, EFD_CLOEXEC);
            server_ = std::thread([this] { Serve(); });
            return Start::kFirst;
        }
        if (AskOther()) return Start::kShown;
        if (std::chrono::steady_clock::now() >= until) return Start::kFailed;
        std::this_thread::sleep_for(std::chrono::milliseconds(50));
    }
}

void SingleInstance::Serve() {
    for (;;) {
        pollfd waiting[] = {{listener_, POLLIN, 0}, {stop_, POLLIN, 0}};
        if (poll(waiting, 2, -1) < 0) continue;
        if (waiting[1].revents) return;
        const int other = accept4(listener_, nullptr, nullptr, SOCK_CLOEXEC);
        if (other < 0) continue;
        if (OwnUser(other) && Receive(other) == kShow) {
            show_ = true;
            {
                const std::lock_guard lock(mutex_);
                if (wake_) wake_();
            }
            send(other, kShown.data(), kShown.size(), MSG_NOSIGNAL);
        }
        close(other);
    }
}

void SingleInstance::SetWake(std::function<void()> wake) {
    const std::lock_guard lock(mutex_);
    wake_ = std::move(wake);
}

void SingleInstance::Leave() {
    if (server_.joinable()) {
        const std::uint64_t one = 1;
        while (write(stop_, &one, sizeof one) != sizeof one) {
        }
        server_.join();
    }
    for (int* descriptor : {&listener_, &stop_}) {
        if (*descriptor >= 0) close(std::exchange(*descriptor, -1));
    }
}

}  // namespace ito
