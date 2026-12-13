#include <Arduino.h>
#include <WiFi.h>
#include <HTTPClient.h>

#include "secrets.h" // WiFi and ntfy credentials

// Wifi Connect
void connect_wifi() {
  if (WiFi.status() != WL_CONNECTED) {
    Serial.print("Connecting to WiFi...");
    WiFi.mode(WIFI_STA);
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    while (WiFi.status() != WL_CONNECTED) {
      delay(200);
      Serial.print(".");
    }
    Serial.println("SUCCESS");
  }
}

// Send NTFY command
void ntfy_post(const char* title, const char* command, const char* priority = "default") {
  connect_wifi();

  HTTPClient http;
  http.begin(NTFY_HOST);
  http.setTimeout(5000);
  http.addHeader("Content-Type", "text/plain; charset=utf-8");
  http.addHeader("Title", title);
  http.addHeader("Priority", priority);
  http.addHeader("Authorization", String("Bearer ") + NTFY_TOKEN);

  Serial.printf("Sending ntfy command: %s: %s (%s priority)\n", title, command, priority);
  int httpCode = http.POST((uint8_t*)command, strlen(command));
  Serial.printf("POST status: %d\n", httpCode);
  String response = http.getString();
  Serial.println("Response: " + response);
  http.end();
}

void setup() {
  Serial.begin(115200);
  delay(1000);
  connect_wifi();

  // test code
  ntfy_post("Cat Button Pressed!", "Meow meow meow");
}

void loop() {

}

