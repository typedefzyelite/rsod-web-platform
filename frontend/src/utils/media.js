/** 将后端返回的图片路径转为可通过 Vite /static 代理访问的 URL */
export function resolveMediaUrl(url) {
  if (!url) return ''
  if (url.startsWith('blob:') || url.startsWith('data:')) return url

  if (url.startsWith('http://') || url.startsWith('https://')) {
    try {
      const { pathname } = new URL(url)
      if (pathname.startsWith('/static')) return pathname
    } catch {
      return url
    }
  }

  if (url.startsWith('/static')) return url
  if (url.startsWith('static/')) return `/${url}`

  return url
}
