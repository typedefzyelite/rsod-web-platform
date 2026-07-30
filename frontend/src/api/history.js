import request from "../utils/request";

// 获取推理历史列表
export const getInferenceHistory = (params) => {
  return request({
    url: "/history",
    method: "get",
    params,
  });
};

// 获取历史记录详情
export const getHistoryDetail = (id) => {
  return request({
    url: `/history/${id}`,
    method: "get",
  });
};

// 删除历史记录
export const deleteHistory = (id) => {
  return request({
    url: `/history/${id}`,
    method: "delete",
  });
};

// 下载历史记录结果
export const downloadHistory = (id) => {
  return request({
    url: `/history/${id}/download`,
    method: "get",
    responseType: "blob",
  });
};

// 批量删除历史记录
export const batchDeleteHistory = (ids) => {
  return request({
    url: "/history/batch",
    method: "delete",
    data: { ids },
  });
};
