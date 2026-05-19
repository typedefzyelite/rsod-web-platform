import axios from 'axios'
import { ElMessage } from 'element-plus'

const service = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api',
  timeout: 30000,
})

service.interceptors.request.use(
  (config) => config,
  (error) => Promise.reject(error),
)

service.interceptors.response.use(
  (response) => response.data,
  (error) => {
    ElMessage.error('请求失败：' + (error.response?.data?.message || error.response?.data?.detail || '服务器错误'))
    return Promise.reject(error)
  },
)

export default service
