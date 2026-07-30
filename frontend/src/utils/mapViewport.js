export const clampMapScale = value => Math.min(6, Math.max(0.75, Number(Number(value).toFixed(2))))

export const panForZoomAnchor = ({ panX, panY, oldScale, newScale, anchorX, anchorY, stageWidth, stageHeight }) => {
  if (![panX, panY, oldScale, newScale, anchorX, anchorY, stageWidth, stageHeight].every(Number.isFinite) || oldScale <= 0 || newScale <= 0) return null
  const ratio = newScale / oldScale
  const offsetX = anchorX - stageWidth / 2
  const offsetY = anchorY - stageHeight / 2
  return {
    x: ratio * panX + (1 - ratio) * offsetX,
    y: ratio * panY + (1 - ratio) * offsetY,
  }
}
