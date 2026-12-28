// Runs the rules of ThaLevel on a computer. No framework.
// Build and run: g++ -std=c++17 -Wall -Wextra -Werror firmware/tests/test_level.cc -o /tmp/test_level && /tmp/test_level

#include <cstdint>
#include <cstdio>

#include "../boards/tha-freenove-2.8/tha_level.h"

// assert() is disabled by NDEBUG, so the checks are explicit and always run.
#define CHECK(cond)                                                          \
    do {                                                                     \
        if (!(cond)) {                                                       \
            std::printf("%s:%d: CHECK failed: %s\n", __FILE__, __LINE__, #cond); \
            return 1;                                                        \
        }                                                                    \
    } while (0)

using Kind = ThaLevel::Kind;

int main() {
    ThaLevel level;

    // The first values are not a change, and neither are the same ones again.
    CHECK(!level.Update(0, 70, 100));
    CHECK(!level.Update(40, 70, 100));
    CHECK(!level.visible());

    // A change shows, with the old and the new value, and hides when the time is over.
    CHECK(level.Update(1000, 70, 50));
    CHECK(level.visible() && level.kind() == Kind::kBrightness && level.from() == 100 && level.to() == 50);
    CHECK(!level.Update(1000 + ThaLevel::kShowMs - 1, 70, 50));
    CHECK(level.visible());
    CHECK(!level.Update(1000 + ThaLevel::kShowMs, 70, 50));
    CHECK(!level.visible());

    // A second change starts the time again.
    CHECK(level.Update(10000, 60, 50));
    CHECK(level.kind() == Kind::kVolume && level.from() == 70 && level.to() == 60);
    CHECK(level.Update(12000, 50, 50));
    CHECK(level.from() == 60 && level.to() == 50);
    CHECK(!level.Update(10000 + ThaLevel::kShowMs, 50, 50));
    CHECK(level.visible());

    // The other kind takes over and starts from its own old value.
    CHECK(level.Update(13000, 50, 80));
    CHECK(level.kind() == Kind::kBrightness && level.from() == 50 && level.to() == 80);

    // Both together: the brightness shows, and the volume does not come back later.
    CHECK(level.Update(20000, 0, 10));
    CHECK(level.kind() == Kind::kBrightness && level.from() == 80 && level.to() == 10);
    CHECK(!level.Update(20040, 0, 10));

    // Up from 0.
    CHECK(level.Update(30000, 10, 10));
    CHECK(level.kind() == Kind::kVolume && level.from() == 0 && level.to() == 10);

    std::printf("ok\n");
    return 0;
}
