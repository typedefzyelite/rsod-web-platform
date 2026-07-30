/** 将后端返回的 /static/... 转为浏览器可访问地址（走 Vite 代理） */
export function buildStaticUrl(path) {
  if (!path) return "";
  if (/^https?:\/\//i.test(path)) return path;
  return path.startsWith("/") ? path : `/${path}`;
}
