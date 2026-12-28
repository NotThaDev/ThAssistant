#ifndef THA_BACKLIGHT_H
#define THA_BACKLIGHT_H

#include "backlight.h"

// brightness() moves one point at a time after a change; the slider needs the value it is going to.
class ThaBacklight : public PwmBacklight {
public:
    using PwmBacklight::PwmBacklight;
    int target() const { return target_brightness_; }
};

#endif  // THA_BACKLIGHT_H
