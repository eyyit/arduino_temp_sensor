#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <sstream>
#include <string>

#include "wifi_ssid_bound.h"

struct FakeBssInfo {
  uint8_t ssid[32];
  uint8_t ssid_len;
};

int main() {
  char buf[33];

  // 1. Full 32-byte non-null-terminated SSID must preserve all 32 bytes and NUL-terminate.
  FakeBssInfo full{};
  std::memset(full.ssid, 'A', sizeof(full.ssid));
  full.ssid_len = 32;
  std::memset(buf, '!', sizeof(buf));
  size_t len = esphome::wifi::copy_bounded_ssid(buf, full.ssid, full.ssid_len);
  assert(len == 32);
  assert(buf[32] == '\0');
  assert(std::string(buf) == std::string(32, 'A'));

  // 2. Oversized ssid_len (> 32) must clamp to sizeof(ssid) = 32 and NUL-terminate.
  FakeBssInfo over{};
  std::memset(over.ssid, 'B', sizeof(over.ssid));
  over.ssid_len = 255;
  std::memset(buf, '!', sizeof(buf));
  len = esphome::wifi::copy_bounded_ssid(buf, over.ssid, over.ssid_len);
  assert(len == 32);
  assert(buf[32] == '\0');
  assert(std::string(buf) == std::string(32, 'B'));

  // 3. Short ssid_len must ignore trailing uninitialized bytes in ssid[].
  FakeBssInfo short_ssid{};
  std::memset(short_ssid.ssid, 'X', sizeof(short_ssid.ssid));
  std::memcpy(short_ssid.ssid, "HomeWiFi", 8);
  short_ssid.ssid_len = 8;
  len = esphome::wifi::copy_bounded_ssid(buf, short_ssid.ssid, short_ssid.ssid_len);
  assert(len == 8);
  assert(buf[8] == '\0');
  assert(std::string(buf) == "HomeWiFi");

  // 4. Zero-length hidden SSID produces empty NUL-terminated string.
  FakeBssInfo empty{};
  std::memset(empty.ssid, 'Z', sizeof(empty.ssid));
  empty.ssid_len = 0;
  len = esphome::wifi::copy_bounded_ssid(buf, empty.ssid, empty.ssid_len);
  assert(len == 0);
  assert(buf[0] == '\0');

  // 5. Verify production wifi_component_esp8266.cpp calls copy_bounded_ssid and never raw-casts it->ssid.
  std::ifstream src("components/wifi/wifi_component_esp8266.cpp");
  assert(src.good());
  std::ostringstream oss;
  oss << src.rdbuf();
  std::string text = oss.str();
  assert(text.find("#include \"wifi_ssid_bound.h\"") != std::string::npos);
  assert(text.find("copy_bounded_ssid(ssid_buf, it->ssid, it->ssid_len)") != std::string::npos);
  assert(text.find("reinterpret_cast<const char *>(it->ssid)") == std::string::npos);

  std::puts("PASS: wifi_ssid_bound_test (production helper copy_bounded_ssid + source check)");
  return 0;
}
