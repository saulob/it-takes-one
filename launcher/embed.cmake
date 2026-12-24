# Turns a file into a C++ source with its bytes in an array. From dragons-crown-pro-pc.
#   cmake -DINPUT=<file> -DOUTPUT=<file.cpp> -DSYMBOL=<name> -P embed.cmake
file(READ "${INPUT}" hex HEX)
string(LENGTH "${hex}" hex_length)
math(EXPR size "${hex_length} / 2")
string(REGEX REPLACE "([0-9a-f][0-9a-f])" "0x\\1," bytes "${hex}")
file(WRITE "${OUTPUT}" "#include <cstddef>
#include <cstdint>

namespace ito {

extern const uint8_t ${SYMBOL}[] = {
${bytes}
};
extern const size_t ${SYMBOL}Size = ${size};

}  // namespace ito
")
