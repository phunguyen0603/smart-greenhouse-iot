#include "tinyml_task.h"
#include "global.h"
#include "model.h"

#include <TensorFlowLite_ESP32.h>
#include "tensorflow/lite/micro/all_ops_resolver.h"
#include "tensorflow/lite/micro/micro_error_reporter.h"
#include "tensorflow/lite/micro/micro_interpreter.h"
#include "tensorflow/lite/schema/schema_generated.h"

namespace {
    tflite::ErrorReporter *error_reporter = nullptr;
    const tflite::Model *model = nullptr;
    tflite::MicroInterpreter *interpreter = nullptr;
    TfLiteTensor *input = nullptr;
    TfLiteTensor *output = nullptr;

    constexpr int kTensorArenaSize = 10 * 1024;
    alignas(16) uint8_t tensor_arena[kTensorArenaSize];
}

void setup_tinyml() {
    Serial.println("[TinyML] Initializing TensorFlow Lite Micro...");
    static tflite::MicroErrorReporter micro_error_reporter;
    error_reporter = &micro_error_reporter;

    model = tflite::GetModel(g_model_data);
    if (model->version() != TFLITE_SCHEMA_VERSION) {
        error_reporter->Report("Model schema version mismatch: %d != %d",
                               model->version(), TFLITE_SCHEMA_VERSION);
        return;
    }

    static tflite::AllOpsResolver resolver;
    static tflite::MicroInterpreter static_interpreter(
        model, resolver, tensor_arena, kTensorArenaSize, error_reporter);
    interpreter = &static_interpreter;

    TfLiteStatus allocate_status = interpreter->AllocateTensors();
    if (allocate_status != kTfLiteOk) {
        error_reporter->Report("AllocateTensors() failed");
        return;
    }

    input = interpreter->input(0);
    output = interpreter->output(0);
    Serial.println("[TinyML] Model loaded and tensors allocated successfully.");
}

void tinyml_task(void *pvParameters) {
    vTaskDelay(pdMS_TO_TICKS(1500)); // Allow sensor task to collect initial data
    setup_tinyml();

    while (1) {
        if (!interpreter) {
            vTaskDelay(pdMS_TO_TICKS(5000));
            continue;
        }

        // Snapshot 4 input features safely via FreeRTOS Mutex
        float t = glob_temperature, h = glob_humidity, dt = glob_delta_temp, dh = glob_delta_humi;
        if (glob_data_mutex && xSemaphoreTake(glob_data_mutex, pdMS_TO_TICKS(50)) == pdTRUE) {
            t = glob_temperature;
            h = glob_humidity;
            dt = glob_delta_temp;
            dh = glob_delta_humi;
            xSemaphoreGive(glob_data_mutex);
        }

        // Skip TinyML until real sensor data (> 5.0) is available
        if (t < 5.0f || h < 5.0f) {
            vTaskDelay(pdMS_TO_TICKS(2000));
            continue;
        }

        // Standardize using StandardScaler parameters from model.h (inherited from TinyML_ESP32 lab)
        // Formula: z = (x - mean) / std
        input->data.f[0] = (t  - FEATURE_MEANS[0]) / FEATURE_STDS[0];
        input->data.f[1] = (h  - FEATURE_MEANS[1]) / FEATURE_STDS[1];
        input->data.f[2] = (dt - FEATURE_MEANS[2]) / FEATURE_STDS[2];
        input->data.f[3] = (dh - FEATURE_MEANS[3]) / FEATURE_STDS[3];

        uint32_t t_start = micros();
        TfLiteStatus invoke_status = interpreter->Invoke();
        uint32_t t_elapsed = micros() - t_start;

        if (invoke_status == kTfLiteOk) {
            float p_opt  = output->data.f[0];
            float p_dry  = output->data.f[1];
            float p_mold = output->data.f[2];

            int best_class = 0;
            float max_prob = p_opt;

            if (p_dry > max_prob) {
                best_class = 1;
                max_prob = p_dry;
            }
            if (p_mold > max_prob) {
                best_class = 2;
                max_prob = p_mold;
            }

            if (glob_data_mutex && xSemaphoreTake(glob_data_mutex, pdMS_TO_TICKS(50)) == pdTRUE) {
                glob_inference_time_us = t_elapsed;
                glob_ai_state = best_class;
                glob_ai_confidence = max_prob;
                xSemaphoreGive(glob_data_mutex);
            } else {
                glob_inference_time_us = t_elapsed;
                glob_ai_state = best_class;
                glob_ai_confidence = max_prob;
            }

            Serial.printf("[TinyML] T=%.1f H=%.1f | State: %s (Prob: %.2f) | Inference Time: %lu us\n",
                          t, h,
                          getStateString((ClimateHealthState)best_class),
                          max_prob, t_elapsed);
        } else {
            Serial.println("[TinyML] Inference invocation failed!");
        }

        vTaskDelay(pdMS_TO_TICKS(5000));
    }
}
