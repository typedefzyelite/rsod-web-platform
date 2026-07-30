import request from "../utils/request";

// 获取用户资料
export const getProfile = () => {
  return request({
    url: "/profile",
    method: "get",
  });
};

// 更新用户资料
export const updateProfile = (data) => {
  return request({
    url: "/profile",
    method: "put",
    data,
  });
};

// 上传头像
export const uploadAvatar = (formData) => {
  return request({
    url: "/profile/avatar",
    method: "post",
    data: formData,
    headers: {
      "Content-Type": "multipart/form-data",
    },
  });
};

// 修改密码
export const changePassword = (data) => {
  return request({
    url: "/profile/change-password",
    method: "post",
    data,
  });
};

// 获取用户统计
export const getUserStats = () => {
  return request({
    url: "/profile/stats",
    method: "get",
  });
};

// 获取偏好设置
export const getPreferences = () => {
  return request({
    url: "/profile/preferences",
    method: "get",
  });
};

// 保存偏好设置
export const savePreferences = (data) => {
  return request({
    url: "/profile/preferences",
    method: "put",
    data,
  });
};

// 获取通知列表
export const getNotifications = (params) => {
  return request({
    url: "/profile/notifications",
    method: "get",
    params,
  });
};

// 标记通知已读
export const markNotificationRead = (id) => {
  return request({
    url: `/profile/notifications/${id}/read`,
    method: "post",
  });
};

// 获取API密钥列表
export const getApiKeys = () => {
  return request({
    url: "/profile/api-keys",
    method: "get",
  });
};

// 创建API密钥
export const createApiKey = (data) => {
  return request({
    url: "/profile/api-keys",
    method: "post",
    data,
  });
};

// 删除API密钥
export const deleteApiKey = (id) => {
  return request({
    url: `/profile/api-keys/${id}`,
    method: "delete",
  });
};

// 切换API密钥状态
export const toggleApiKey = (id) => {
  return request({
    url: `/profile/api-keys/${id}/toggle`,
    method: "post",
  });
};

// 获取存储使用情况
export const getStorageUsage = () => {
  return request({
    url: "/profile/storage",
    method: "get",
  });
};

// 导出用户数据
export const exportUserData = () => {
  return request({
    url: "/profile/export",
    method: "post",
  });
};

// 获取AI配置
export const getAiConfig = () => {
  return request({
    url: "/profile/ai-config",
    method: "get",
  });
};

// 保存AI配置
export const saveAiConfig = (data) => {
  return request({
    url: "/profile/ai-config",
    method: "put",
    data,
  });
};

// 测试AI连接
export const testAiConnection = (data) => {
  return request({
    url: "/profile/ai-config/test",
    method: "post",
    data,
    timeout: 60000,
  });
};
