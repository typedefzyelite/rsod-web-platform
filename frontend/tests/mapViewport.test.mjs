import assert from 'node:assert/strict'
import test from 'node:test'

import { panForZoomAnchor } from '../src/utils/mapViewport.js'

const transformedPoint = ({ pointX, pointY, stageWidth, stageHeight, scale, pan }) => ({
  x: stageWidth / 2 + (pointX - stageWidth / 2) * scale + pan.x,
  y: stageHeight / 2 + (pointY - stageHeight / 2) * scale + pan.y,
})

test('zoom anchor stays at the same screen coordinate after prior pan', () => {
  const input = {
    panX: 143,
    panY: -87,
    oldScale: 1.5,
    newScale: 3.25,
    anchorX: 710,
    anchorY: 180,
    stageWidth: 960,
    stageHeight: 600,
  }
  const nextPan = panForZoomAnchor(input)
  const sourcePoint = {
    x: input.stageWidth / 2 + (input.anchorX - input.stageWidth / 2 - input.panX) / input.oldScale,
    y: input.stageHeight / 2 + (input.anchorY - input.stageHeight / 2 - input.panY) / input.oldScale,
  }
  const screenPoint = transformedPoint({
    pointX: sourcePoint.x,
    pointY: sourcePoint.y,
    stageWidth: input.stageWidth,
    stageHeight: input.stageHeight,
    scale: input.newScale,
    pan: nextPan,
  })
  assert.ok(Math.abs(screenPoint.x - input.anchorX) < 1e-9)
  assert.ok(Math.abs(screenPoint.y - input.anchorY) < 1e-9)
})
