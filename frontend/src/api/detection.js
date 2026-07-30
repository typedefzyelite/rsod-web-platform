import request from "../utils/request";

// 单图检测接口
export const detectSingleImage = (data) => {
  return request({
    url: "/detection/single",
    method: "post",
    data,
    // macOS Docker 使用 CPU 推理，首次分析可能较慢。
    timeout: 10 * 60 * 1000,
    headers: {
      "Content-Type": "multipart/form-data",
    },
  });
};

// 获取检测历史
export const getDetectionHistory = (params) => {
  return request({
    url: "/detection/history",
    method: "get",
    params,
  });
};

// 获取检测详情
export const getDetectionDetail = (id) => {
  return request({
    url: `/detection/detail/${id}`,
    method: "get",
  });
};

// 获取可用模型列表
export const getModelList = () => {
  return request({
    url: "/detection/models/list",
    method: "get",
  });
};

// 获取目标库列表
export const getTargetList = () => {
  return request({
    url: "/detection/targets/list",
    method: "get",
  });
};
