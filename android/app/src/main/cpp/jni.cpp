// The door between the Java screen and the emulator
#include <jni.h>
#include <stdlib.h>
#include <unistd.h>
#include <string>
#include "render.h"

struct Java : Listener {
    JNIEnv* env; jobject job; jmethodID onFrame, onSay;
    void frame() override { if (!env->ExceptionCheck()) env->CallVoidMethod(job, onFrame); }
    void say(const char* text, int percent) override
    {
        if (env->ExceptionCheck()) return;
        jstring s = env->NewStringUTF(text);
        env->CallVoidMethod(job, onSay, s, percent);
        env->DeleteLocalRef(s);
    }
};

// Returns "+what was rendered" or "-what went wrong"
extern "C" JNIEXPORT jstring JNICALL
Java_com_denny82044_mpdsrenderergtlo_RenderJob_render(JNIEnv* env, jobject job, jstring folder, jintArray chars, jint detail)
{
    int who[4] = { 0, 1, 2, 3 };
    env->GetIntArrayRegion(chars, 0, env->GetArrayLength(chars) > 4 ? 4 : env->GetArrayLength(chars), who);
    const char* c = env->GetStringUTFChars(folder, 0);
    const std::string dir(c);
    env->ReleaseStringUTFChars(folder, c);
    setenv("HOME", dir.c_str(), 1);
    chdir(dir.c_str());
    Java java;
    java.env = env; java.job = job;
    jclass type = env->GetObjectClass(job);
    java.onFrame = env->GetMethodID(type, "frame", "()V");
    java.onSay = env->GetMethodID(type, "say", "(Ljava/lang/String;I)V");
    std::string result;
    const std::string problem = render_run((dir + "/rom.nds").c_str(), (dir + "/render.sav").c_str(),
        (dir + "/run.mprp").c_str(), dir.c_str(), (dir + "/sound.wav").c_str(), who, detail, java, &result);
    if (env->ExceptionCheck()) return 0;
    return env->NewStringUTF((problem.empty() ? "+" + result : "-" + problem).c_str());
}

extern "C" JNIEXPORT void JNICALL
Java_com_denny82044_mpdsrenderergtlo_RenderJob_fill(JNIEnv* env, jobject, jint width, jint scale,
    jobject y, jint yRow, jint yStep, jobject u, jint uRow, jint uStep, jobject v, jint vRow, jint vStep)
{
    fill_yuv(width, scale, (uint8_t*)env->GetDirectBufferAddress(y), yRow, yStep,
             (uint8_t*)env->GetDirectBufferAddress(u), uRow, uStep,
             (uint8_t*)env->GetDirectBufferAddress(v), vRow, vStep);
}
