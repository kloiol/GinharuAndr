#pragma once

#define VK_USE_PLATFORM_ANDROID_KHR
#include <vulkan/vulkan.h>
#include <android/native_window.h>

#include <cstdint>
#include <string>
#include <vector>

class VulkanRenderer {
public:
    VulkanRenderer() = default;
    ~VulkanRenderer();

    bool initialize(ANativeWindow* window);
    void resize(int32_t width, int32_t height);
    bool renderFrame(float phase);
    bool uploadRgbaTexture(const uint8_t* rgba, uint32_t width, uint32_t height);
    void clearTexture();
    void shutdown();

    std::string getDeviceInfo() const;
    bool isInitialized() const { return initialized_; }

private:
    bool createInstance();
    bool createSurface(ANativeWindow* window);
    bool pickPhysicalDevice();
    bool createLogicalDevice();
    bool createSwapchain();
    bool createImageViews();
    bool createRenderPass();
    bool createFramebuffers();
    bool createCommandPoolAndBuffer();
    bool createSyncObjects();

    uint32_t findMemoryType(uint32_t typeFilter, VkMemoryPropertyFlags properties) const;
    void destroyTextureResources();
    void cleanupSwapchain();
    bool recreateSwapchain();

    ANativeWindow* window_ = nullptr;
    VkInstance instance_ = VK_NULL_HANDLE;
    VkSurfaceKHR surface_ = VK_NULL_HANDLE;
    VkPhysicalDevice physicalDevice_ = VK_NULL_HANDLE;
    VkDevice device_ = VK_NULL_HANDLE;
    VkQueue graphicsQueue_ = VK_NULL_HANDLE;
    uint32_t graphicsQueueFamily_ = 0;

    VkSwapchainKHR swapchain_ = VK_NULL_HANDLE;
    VkFormat swapchainFormat_ = VK_FORMAT_UNDEFINED;
    VkExtent2D swapchainExtent_{0, 0};
    bool swapchainSupportsTransferDst_ = false;
    std::vector<VkImage> swapchainImages_;
    std::vector<VkImageView> swapchainImageViews_;

    VkRenderPass renderPass_ = VK_NULL_HANDLE;
    std::vector<VkFramebuffer> framebuffers_;

    VkCommandPool commandPool_ = VK_NULL_HANDLE;
    VkCommandBuffer commandBuffer_ = VK_NULL_HANDLE;

    VkSemaphore imageAvailableSemaphore_ = VK_NULL_HANDLE;
    VkSemaphore renderFinishedSemaphore_ = VK_NULL_HANDLE;
    VkFence inFlightFence_ = VK_NULL_HANDLE;

    // Single active VRAM texture slot (immediately freed/replaced on image change)
    VkImage texImage_ = VK_NULL_HANDLE;
    VkDeviceMemory texMemory_ = VK_NULL_HANDLE;
    uint32_t texWidth_ = 0;
    uint32_t texHeight_ = 0;
    bool hasTexture_ = false;

    std::string deviceInfo_ = "Vulkan not initialized";
    bool initialized_ = false;
};
