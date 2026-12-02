#pragma once

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstring>

namespace esphome {
namespace wifi {

template<size_t N>
inline size_t copy_bounded_ssid(char (&dst)[N + 1], const uint8_t (&src)[N], size_t raw_len) {
  size_t ssid_len = std::min<size_t>(raw_len, N);
  std::memcpy(dst, src, ssid_len);
  dst[ssid_len] = '\0';
  return ssid_len;
}

}  // namespace wifi
}  // namespace esphome
