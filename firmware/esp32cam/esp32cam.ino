/*
 * IoT Smart Entrance - ESP32-CAM firmware (board: "AI Thinker ESP32-CAM")
 * What it does:
 *   1. Waits for the push button (or PIR sensor) on GPIO13.
 *   2. Takes SHOTS photos, a few seconds apart (1st: driver's face, 2nd: number plate).
 *   3. Sends each JPEG to the Python server over WiFi.
 *   4. Polls the server until the guard decides; if ALLOWED it pulses the gate relay.
 * All the heavy AI work (face + plate) happens on the server, NOT on the ESP32.
 */
#include "esp_camera.h"        // camera driver
#include <WiFi.h>              // WiFi connection
#include <HTTPClient.h>        // HTTP requests

// ======== EDIT THESE SETTINGS ========
const char* WIFI_SSID   = "YOUR_WIFI_NAME";            // your WiFi name
const char* WIFI_PASS   = "YOUR_WIFI_PASSWORD";        // your WiFi password
const char* SERVER      = "http://192.168.1.50:8000";  // server IP + port (no trailing slash)
const char* DEVICE_KEY  = "change-me-device";          // must equal DEVICE_KEY on the server
const char* DEVICE_ID   = "gate1";                     // name of this gate
const int   SHOTS       = 2;                           // photos per arrival
const int   SHOT_GAP_MS = 4000;                        // pause between photos (time to show plate)
const int   WAIT_SEC    = 90;                          // how long to wait for the guard
const int   OPEN_MS     = 5000;                        // how long the gate relay stays on
// ======== PINS ========
const int PIN_BUTTON = 13;     // push button to GND (use INPUT_PULLUP)
const int PIN_RELAY  = 14;     // relay module IN pin (GPIO12 is avoided: boot strapping pin)
const int PIN_LED    = 33;     // small red on-board LED (LOW = on)

// ---- AI Thinker ESP32-CAM camera pin map (fixed by the board design) ----
#define PWDN_GPIO_NUM 32
#define RESET_GPIO_NUM -1
#define XCLK_GPIO_NUM 0
#define SIOD_GPIO_NUM 26
#define SIOC_GPIO_NUM 27
#define Y9_GPIO_NUM 35
#define Y8_GPIO_NUM 34
#define Y7_GPIO_NUM 39
#define Y6_GPIO_NUM 36
#define Y5_GPIO_NUM 21
#define Y4_GPIO_NUM 19
#define Y3_GPIO_NUM 18
#define Y2_GPIO_NUM 5
#define VSYNC_GPIO_NUM 25
#define HREF_GPIO_NUM 23
#define PCLK_GPIO_NUM 22

// Configure and start the camera. Returns true on success.
bool startCamera() {
  camera_config_t c;                         // camera settings structure
  c.ledc_channel = LEDC_CHANNEL_0;           // PWM channel for the camera clock
  c.ledc_timer   = LEDC_TIMER_0;             // PWM timer for the camera clock
  c.pin_d0 = Y2_GPIO_NUM; c.pin_d1 = Y3_GPIO_NUM; c.pin_d2 = Y4_GPIO_NUM; c.pin_d3 = Y5_GPIO_NUM;  // data pins 0-3
  c.pin_d4 = Y6_GPIO_NUM; c.pin_d5 = Y7_GPIO_NUM; c.pin_d6 = Y8_GPIO_NUM; c.pin_d7 = Y9_GPIO_NUM;  // data pins 4-7
  c.pin_xclk = XCLK_GPIO_NUM; c.pin_pclk = PCLK_GPIO_NUM;       // clock pins
  c.pin_vsync = VSYNC_GPIO_NUM; c.pin_href = HREF_GPIO_NUM;     // sync pins
  c.pin_sccb_sda = SIOD_GPIO_NUM; c.pin_sccb_scl = SIOC_GPIO_NUM; // I2C-like control bus
  c.pin_pwdn = PWDN_GPIO_NUM; c.pin_reset = RESET_GPIO_NUM;     // power-down / reset pins
  c.xclk_freq_hz = 20000000;                 // 20 MHz camera clock
  c.pixel_format = PIXFORMAT_JPEG;           // camera compresses to JPEG itself (saves RAM + bandwidth)
  c.grab_mode = CAMERA_GRAB_LATEST;          // always give the newest frame
  c.frame_size = FRAMESIZE_SVGA;             // 800x600: enough detail for plates
  c.jpeg_quality = 12;                       // 10 = best quality, 63 = worst
  c.fb_count = 2;                            // two frame buffers (needs PSRAM, the AI Thinker has it)
  c.fb_location = CAMERA_FB_IN_PSRAM;        // store frames in external PSRAM
  return esp_camera_init(&c) == ESP_OK;      // start the camera
}

// Take one photo and POST it to the server. Returns true if the server accepted it.
bool sendPhoto() {
  camera_fb_t* fb = esp_camera_fb_get();     // throw away a stale frame first
  if (fb) esp_camera_fb_return(fb);          // give it back immediately
  fb = esp_camera_fb_get();                  // now grab a fresh frame
  if (!fb) { Serial.println("capture failed"); return false; }   // camera error
  HTTPClient http;                           // HTTP client object
  http.begin(String(SERVER) + "/api/device/capture?device=" + DEVICE_ID);  // target URL
  http.addHeader("Content-Type", "image/jpeg");   // body is a JPEG
  http.addHeader("X-Device-Key", DEVICE_KEY);     // secret key
  int code = http.POST(fb->buf, fb->len);    // send the raw JPEG bytes
  Serial.printf("upload -> HTTP %d : %s\n", code, http.getString().c_str());  // show server reply
  http.end();                                // close connection
  esp_camera_fb_return(fb);                  // release the frame buffer (IMPORTANT, avoids memory leak)
  return code == 200;                        // true when OK
}

// Pulse the relay to open the gate.
void openGate() {
  Serial.println("GATE OPEN");               // log
  digitalWrite(PIN_RELAY, HIGH);             // relay on
  delay(OPEN_MS);                            // keep open
  digitalWrite(PIN_RELAY, LOW);              // relay off
}

// Ask the server for the guard's decision until we get one or time runs out.
void waitForDecision() {
  for (int i = 0; i < WAIT_SEC; i++) {       // one check per second
    HTTPClient http;                         // new request each time
    http.begin(String(SERVER) + "/api/device/poll?device=" + DEVICE_ID);  // poll URL
    http.addHeader("X-Device-Key", DEVICE_KEY);   // secret key
    if (http.GET() == 200) {                 // server answered
      String body = http.getString();        // e.g. {"command":"open","entry_id":7}
      http.end();                            // close
      if (body.indexOf("\"open\"") >= 0) { openGate(); return; }          // allowed
      if (body.indexOf("\"deny\"") >= 0) {                                 // denied: blink LED 5 times
        for (int k = 0; k < 5; k++) { digitalWrite(PIN_LED, LOW); delay(150); digitalWrite(PIN_LED, HIGH); delay(150); }
        return;
      }
    } else http.end();                       // always close on error too
    delay(1000);                             // wait 1 s before next poll
  }
  Serial.println("no decision (timeout)");   // guard did not answer
}

// Reconnect WiFi if it dropped (important for 24/7 use).
void ensureWifi() {
  if (WiFi.status() == WL_CONNECTED) return; // already fine
  WiFi.begin(WIFI_SSID, WIFI_PASS);          // (re)connect
  while (WiFi.status() != WL_CONNECTED) delay(500);   // wait until connected
  Serial.println(WiFi.localIP());            // print our IP
}

void setup() {
  Serial.begin(115200);                      // serial monitor for debugging
  pinMode(PIN_BUTTON, INPUT_PULLUP);         // button reads LOW when pressed
  pinMode(PIN_RELAY, OUTPUT); digitalWrite(PIN_RELAY, LOW);   // relay off at boot
  pinMode(PIN_LED, OUTPUT);   digitalWrite(PIN_LED, HIGH);    // LED off
  if (!startCamera()) { Serial.println("camera init failed"); delay(3000); ESP.restart(); }  // reboot if camera dead
  WiFi.mode(WIFI_STA);                       // station mode (client)
  ensureWifi();                              // connect
}

void loop() {
  ensureWifi();                              // keep WiFi alive
  if (digitalRead(PIN_BUTTON) == LOW) {      // vehicle arrived (button / PIR pulled pin low)
    delay(50);                               // debounce
    for (int s = 0; s < SHOTS; s++) {        // take the configured number of photos
      digitalWrite(PIN_LED, LOW);            // LED on = photo about to be taken
      sendPhoto();                           // capture + upload
      digitalWrite(PIN_LED, HIGH);           // LED off
      if (s < SHOTS - 1) delay(SHOT_GAP_MS); // let the driver show the plate / reposition
    }
    waitForDecision();                       // wait for guard, open gate if allowed
    delay(2000);                             // small cool-down to avoid double triggers
  }
  delay(50);                                 // idle (keeps watchdog happy)
}
