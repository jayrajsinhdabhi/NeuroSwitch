#include <Wire.h>
#include <Adafruit_ADS1X15.h>

Adafruit_ADS1115 adc;
const uint32_t samplePeriodUs = 4000;
const uint8_t blinkLed = 8;
const uint8_t doubleBlinkLed = 9;
const uint32_t doubleBlinkWindowUs = 900000;
const int16_t triggerCounts = 2080;  // 0.26 V above baseline.
const int16_t releaseCounts = 1200;  // 0.15 V above baseline.
const uint16_t calibrationSamples = 500;
const uint16_t maxPulseSamples = 113;
uint32_t nextSampleUs;
bool pendingBlink = false;
uint32_t firstBlinkUs;
uint32_t previousBlinkUs;
bool hasPreviousBlink = false;
float baseline;
uint16_t settledSamples = 0;
uint16_t highSamples = 0;
uint16_t pulseSamples = 0;
uint16_t offsetSamples = 0;
uint16_t cooldownSamples = 0;

bool detectBlink(int16_t raw) {
  // Reject readings pinned near ground or the observed upper rail.
  if (raw < 800 || raw > 24800) {
    settledSamples = highSamples = pulseSamples = offsetSamples = 0;
    pendingBlink = false;
    return false;
  }
  if (settledSamples < calibrationSamples) {
    if (settledSamples == 0) baseline = raw;
    baseline += 0.012f * (raw - baseline);
    ++settledSamples;
    return false;
  }

  if (cooldownSamples > 0) --cooldownSamples;
  const float deviation = raw - baseline;
  if (deviation > triggerCounts || deviation < -triggerCounts) {
    if (++offsetSamples >= 188) {
      settledSamples = highSamples = pulseSamples = offsetSamples = 0;
      pendingBlink = false;
      return false;
    }
  } else {
    offsetSamples = 0;
  }

  if (pulseSamples > 0) {
    if (deviation < releaseCounts) {
      const bool blink = pulseSamples >= 6 && pulseSamples <= maxPulseSamples;
      pulseSamples = highSamples = 0;
      if (blink) cooldownSamples = 12;
      return blink;
    }
    if (pulseSamples <= maxPulseSamples) ++pulseSamples;
    return false;
  }
  if (deviation >= triggerCounts && cooldownSamples == 0) {
    if (++highSamples >= 3) pulseSamples = highSamples;
  } else {
    highSamples = 0;
    if (deviation > -releaseCounts && deviation < releaseCounts) {
      baseline += 0.004f * deviation;
    }
  }
  return false;
}

void setGestureLed(uint8_t pin) {
  digitalWrite(blinkLed, pin == blinkLed ? HIGH : LOW);
  digitalWrite(doubleBlinkLed, pin == doubleBlinkLed ? HIGH : LOW);
}

void setup() {
  Serial.begin(115200);
  pinMode(blinkLed, OUTPUT);
  digitalWrite(blinkLed, LOW);
  pinMode(doubleBlinkLed, OUTPUT);
  digitalWrite(doubleBlinkLed, LOW);
  Wire.begin();
  if (!adc.begin(0x48)) {
    digitalWrite(doubleBlinkLed, HIGH);
    while (true) {
      Serial.println(F("# ERROR: ADS1115 missing at 0x48"));
      delay(1000);
    }
  }

  adc.setGain(GAIN_ONE);  // 125 microvolts per count.
  adc.setDataRate(RATE_ADS1115_250SPS);
  adc.startADCReading(ADS1X15_REG_CONFIG_MUX_SINGLE_0, true);
  Serial.println(F("#READY,NeuroSwitch LED logger,900 ms"));
  nextSampleUs = micros() + samplePeriodUs;
}

void loop() {
  const uint32_t now = micros();

  if (static_cast<int32_t>(now - nextSampleUs) < 0) {
    return;
  }

  nextSampleUs += samplePeriodUs;
  if (static_cast<int32_t>(now - nextSampleUs) >= 0) {
    nextSampleUs = now + samplePeriodUs;
  }

  const int16_t raw = adc.getLastConversionResults();
  const bool blink = detectBlink(raw);

  if (pendingBlink && now - firstBlinkUs > doubleBlinkWindowUs) {
    pendingBlink = false;
  }

  if (blink) {
    const bool isDouble = pendingBlink;
    if (isDouble) {
      setGestureLed(doubleBlinkLed);
      pendingBlink = false;
    } else {
      firstBlinkUs = now;
      pendingBlink = true;
      setGestureLed(blinkLed);
    }
    Serial.print(F("#BLINK,"));
    Serial.print(now);
    Serial.print(',');
    if (hasPreviousBlink) Serial.print(now - previousBlinkUs);
    Serial.print(',');
    Serial.println(isDouble ? F("RED") : F("GREEN"));
    previousBlinkUs = now;
    hasPreviousBlink = true;
  }

  Serial.print(now);
  Serial.print(',');
  Serial.println(raw);
}
