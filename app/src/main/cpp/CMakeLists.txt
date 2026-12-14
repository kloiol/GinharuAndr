cmake_minimum_required(VERSION 3.22.1)
project("ginharu_vulkan" LANGUAGES CXX)

add_library(ginharu_vulkan SHARED
    vulkan_renderer.cpp
    siglus_key_finder.cpp
    siglus_g00_decoder.cpp
    siglus_scene_parser.cpp
    jni_bridge.cpp
)

target_compile_features(ginharu_vulkan PRIVATE cxx_std_17)

find_library(log-lib log)
find_library(android-lib android)
find_library(vulkan-lib vulkan)

target_link_libraries(ginharu_vulkan
    PRIVATE
        ${vulkan-lib}
        ${android-lib}
        ${log-lib}
)
