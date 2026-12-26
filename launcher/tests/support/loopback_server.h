// A web server for this program alone, on 127.0.0.1: what a release page answers, whole or cut short.
#pragma once

#include <arpa/inet.h>
#include <netinet/in.h>
#include <poll.h>
#include <sys/socket.h>
#include <unistd.h>

#include <algorithm>
#include <atomic>
#include <map>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

struct Answer {
    std::string body;
    size_t sent = std::string::npos;  // the connection ends after this many bytes of the body
    int status = 200;
};

class LoopbackServer {
public:
    LoopbackServer() {
        listener_ = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
        sockaddr_in address{};
        address.sin_family = AF_INET;
        address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        socklen_t size = sizeof address;
        if (bind(listener_, reinterpret_cast<sockaddr*>(&address), size) == 0 && listen(listener_, 8) == 0 &&
            getsockname(listener_, reinterpret_cast<sockaddr*>(&address), &size) == 0) {
            port_ = ntohs(address.sin_port);
        }
        thread_ = std::thread([this] { Serve(); });
    }
    ~LoopbackServer() {
        stop_ = true;
        thread_.join();
        close(listener_);
    }

    std::string Url(const std::string& path) const { return "http://127.0.0.1:" + std::to_string(port_) + "/" + path; }
    void Set(const std::string& path, Answer answer) {
        const std::lock_guard lock(mutex_);
        answers_["/" + path] = std::move(answer);
    }
    std::vector<std::string> Requests() {
        const std::lock_guard lock(mutex_);
        return requests_;
    }

private:
    void Serve() {
        while (!stop_) {
            pollfd ready{listener_, POLLIN, 0};
            if (poll(&ready, 1, 50) <= 0) continue;
            const int client = accept4(listener_, nullptr, nullptr, SOCK_CLOEXEC);
            if (client < 0) continue;
            const timeval limit{5, 0};
            setsockopt(client, SOL_SOCKET, SO_RCVTIMEO, &limit, sizeof limit);
            std::string request;
            char buffer[2048];
            while (request.find("\r\n\r\n") == std::string::npos) {
                const ssize_t count = recv(client, buffer, sizeof buffer, 0);
                if (count <= 0) break;
                request.append(buffer, static_cast<size_t>(count));
            }
            Reply(client, request);
            close(client);
        }
    }
    void Reply(int client, const std::string& request) {
        const size_t begin = request.find(' '), end = request.find(' ', begin + 1);
        if (begin == std::string::npos || end == std::string::npos) return;
        const std::string path = request.substr(begin + 1, end - begin - 1);
        Answer answer{"", std::string::npos, 404};
        {
            const std::lock_guard lock(mutex_);
            requests_.push_back(path);
            if (const auto found = answers_.find(path); found != answers_.end()) answer = found->second;
        }
        std::string reply = "HTTP/1.1 " + std::to_string(answer.status) + " Answer\r\nContent-Length: " + std::to_string(answer.body.size()) + "\r\nConnection: close\r\n\r\n";
        reply += answer.body.substr(0, answer.sent);
        for (size_t at = 0; at < reply.size();) {
            const ssize_t count = send(client, reply.data() + at, reply.size() - at, MSG_NOSIGNAL);
            if (count <= 0) return;
            at += static_cast<size_t>(count);
        }
    }

    int listener_ = -1, port_ = 0;
    std::atomic<bool> stop_{false};
    std::thread thread_;
    std::mutex mutex_;
    std::map<std::string, Answer> answers_;
    std::vector<std::string> requests_;
};
