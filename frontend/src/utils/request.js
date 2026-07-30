import axios from "axios";
import { ElMessage } from "element-plus";
import router from "../router";

/** 解析 FastAPI 返回的错误信息 */
export function getErrorMessage(error) {
  const data = error?.response?.data;
  if (!data) {
    return error?.message || "网络错误，请确认后端已启动";
  }
  if (typeof data.message === "string" && data.message) {
    return data.message;
  }
  if (typeof data.detail === "string") {
    return data.detail;
  }
  if (Array.isArray(data.detail) && data.detail.length > 0) {
    return data.detail.map((d) => d.msg || JSON.stringify(d)).join("；");
  }
  return "请求失败";
}

const service = axios.create({
  // 默认 /api 走 vite.config.js 代理到 8000，避免 127.0.0.1 与 localhost 跨域问题
  baseURL: import.meta.env.VITE_API_BASE_URL || "/api",
  timeout: 30000,
});

// 请求拦截器
service.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem("token");
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => {
    return Promise.reject(error);
  },
);

// 响应拦截器
service.interceptors.response.use(
  (response) => {
    return response.data;
  },
  (error) => {
    const message = getErrorMessage(error);
    const status = error.response?.status;

    if (status === 401) {
      ElMessage.error("登录已过期，请重新登录");
      localStorage.removeItem("token");
      router.push("/login");
    } else if (status === 403) {
      ElMessage.error("权限不足");
    } else {
      ElMessage.error("请求失败：" + message);
    }
    return Promise.reject(error);
  },
);

export default service;
