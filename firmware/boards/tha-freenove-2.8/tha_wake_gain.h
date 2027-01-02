#pragma once

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstdlib>

// The microphone is very quiet (a voice at 2 metres peaks under 1%): MultiNet wakes up by mistake less often
// when it hears it louder. Measured: docs/plans/wake-word-reliability.md
class ThaWakeGain {
public:
    // How many times to raise these samples. A loud voice gets less, so it is never clipped.
    int Next(const int16_t* data, size_t samples) {
        int peak = 0;
        for (size_t i = 0; i < samples; i++) {
            peak = std::max(peak, std::abs(static_cast<int>(data[i])));
        }
        level_ = std::max(peak, level_ - level_ / 16);  // falls slowly, so the gain does not jump inside a word
        return std::clamp(32767 / std::max(level_, 1), 1, 30);
    }

private:
    int level_ = 0;
};
