import { spawn } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const CHROME_PATHS = [
  process.env.CHROME_PATH,
  'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
].filter(Boolean)

const chromePath = CHROME_PATHS.find(existsSync)
if (!chromePath) throw new Error('Chrome executable was not found; set CHROME_PATH')

const baseUrl = (process.argv[2] || 'http://127.0.0.1:4173').replace(/\/$/, '')
const debugPort = 9300 + (process.pid % 500)
const profileDir = mkdtempSync(join(tmpdir(), 'marketpilot-chrome-'))
const screenshotDir = join(tmpdir(), 'marketpilot-performance')
mkdirSync(screenshotDir, { recursive: true })

const chrome = spawn(chromePath, [
  '--headless=new',
  `--remote-debugging-port=${debugPort}`,
  '--remote-debugging-address=127.0.0.1',
  `--user-data-dir=${profileDir}`,
  '--no-first-run',
  '--no-default-browser-check',
  '--disable-background-networking',
  '--disable-default-apps',
  '--disable-extensions',
  '--disable-sync',
  '--metrics-recording-only',
  '--force-color-profile=srgb',
  '--window-size=1440,900',
  'about:blank',
], { stdio: 'ignore' })

const delay = (milliseconds) => new Promise(resolve => setTimeout(resolve, milliseconds))

async function waitForDebugTarget() {
  let lastError
  for (let attempt = 0; attempt < 60; attempt += 1) {
    try {
      const response = await fetch(`http://127.0.0.1:${debugPort}/json`)
      const targets = await response.json()
      const page = targets.find(target => target.type === 'page' && target.webSocketDebuggerUrl)
      if (page) return page
    } catch (error) {
      lastError = error
    }
    await delay(100)
  }
  throw lastError || new Error('Chrome debugging target did not become ready')
}

class CdpClient {
  constructor(url) {
    this.url = url
    this.nextId = 1
    this.pending = new Map()
    this.listeners = new Map()
    this.socket = null
  }

  async connect() {
    this.socket = new WebSocket(this.url)
    await new Promise((resolve, reject) => {
      this.socket.addEventListener('open', resolve, { once: true })
      this.socket.addEventListener('error', reject, { once: true })
    })
    this.socket.addEventListener('message', event => {
      const message = JSON.parse(event.data)
      if (message.id) {
        const pending = this.pending.get(message.id)
        if (!pending) return
        this.pending.delete(message.id)
        clearTimeout(pending.timeout)
        if (message.error) pending.reject(new Error(message.error.message))
        else pending.resolve(message.result)
        return
      }
      const listeners = this.listeners.get(message.method)
      listeners?.forEach(listener => listener(message.params || {}))
    })
  }

  call(method, params = {}, timeoutMs = 15_000) {
    const id = this.nextId
    this.nextId += 1
    return new Promise((resolve, reject) => {
      const timeout = setTimeout(() => {
        this.pending.delete(id)
        reject(new Error(`${method} timed out`))
      }, timeoutMs)
      this.pending.set(id, { resolve, reject, timeout })
      this.socket.send(JSON.stringify({ id, method, params }))
    })
  }

  on(method, listener) {
    const listeners = this.listeners.get(method) || new Set()
    listeners.add(listener)
    this.listeners.set(method, listeners)
    return () => listeners.delete(listener)
  }

  once(method, timeoutMs = 15_000) {
    return new Promise((resolve, reject) => {
      const remove = this.on(method, params => {
        clearTimeout(timeout)
        remove()
        resolve(params)
      })
      const timeout = setTimeout(() => {
        remove()
        reject(new Error(`${method} event timed out`))
      }, timeoutMs)
    })
  }

  close() {
    this.socket?.close()
  }
}

class NetworkCollector {
  constructor(cdp) {
    this.requests = new Map()
    cdp.on('Network.requestWillBeSent', event => {
      this.requests.set(event.requestId, {
        url: event.request.url,
        type: event.type || 'Other',
        mimeType: '',
        bytes: 0,
      })
    })
    cdp.on('Network.responseReceived', event => {
      const request = this.requests.get(event.requestId)
      if (!request) return
      request.type = event.type || request.type
      request.mimeType = event.response.mimeType || ''
    })
    cdp.on('Network.loadingFinished', event => {
      const request = this.requests.get(event.requestId)
      if (request) request.bytes = event.encodedDataLength || 0
    })
  }

  reset() {
    this.requests.clear()
  }

  summary() {
    const requests = [...this.requests.values()]
    const totalBytes = requests.reduce((sum, request) => sum + request.bytes, 0)
    const imageBytes = requests
      .filter(request => request.type === 'Image' || request.mimeType.startsWith('image/'))
      .reduce((sum, request) => sum + request.bytes, 0)
    return {
      requestCount: requests.length,
      totalBytes,
      transferKiB: Number((totalBytes / 1024).toFixed(1)),
      imageBytes,
      imageKiB: Number((imageBytes / 1024).toFixed(1)),
      threeRequested: requests.some(request => request.url.includes('three.module')),
      scripts: requests
        .filter(request => request.type === 'Script')
        .map(request => request.url.split('/').pop()),
      images: requests
        .filter(request => request.type === 'Image' || request.mimeType.startsWith('image/'))
        .map(request => ({ name: request.url.split('/').pop(), bytes: request.bytes })),
    }
  }
}

function metricsMap(result) {
  return Object.fromEntries(result.metrics.map(metric => [metric.name, metric.value]))
}

async function evaluate(cdp, expression) {
  const result = await cdp.call('Runtime.evaluate', {
    expression,
    awaitPromise: true,
    returnByValue: true,
  })
  if (result.exceptionDetails) throw new Error(result.exceptionDetails.text || 'Runtime evaluation failed')
  return result.result.value
}

async function navigate(cdp, network, path, waitMs) {
  await cdp.call('Network.clearBrowserCache')
  network.reset()
  const before = metricsMap(await cdp.call('Performance.getMetrics'))
  const loaded = cdp.once('Page.loadEventFired')
  await cdp.call('Page.navigate', { url: `${baseUrl}${path}` })
  await loaded
  await delay(waitMs)
  const after = metricsMap(await cdp.call('Performance.getMetrics'))
  return { before, after }
}

async function measureMobileRoute(cdp, network, path) {
  const { before, after } = await navigate(cdp, network, path, 6000)
  const pageState = await evaluate(cdp, `(() => ({
    longTasks: window.__marketPilotPerf?.longTasks || [],
    webglCanvases: document.querySelectorAll('.sol-webgl-stage canvas').length
      + document.querySelectorAll('img[src*="particle-face-target"] + div canvas').length,
    staticFrames: document.querySelectorAll('.sol-static-frame').length,
    heading: document.querySelector('h1')?.getAttribute('aria-label')
      || document.querySelector('h1')?.textContent?.trim()
      || '',
  }))()`)
  const longTasks = pageState.longTasks
  const networkSummary = network.summary()
  return {
    path,
    ...networkSummary,
    longTaskCount: longTasks.length,
    longTaskTotalMs: Number(longTasks.reduce((sum, task) => sum + task.duration, 0).toFixed(1)),
    longestTaskMs: Number(Math.max(0, ...longTasks.map(task => task.duration)).toFixed(1)),
    taskDurationMs: Number((after.TaskDuration * 1000).toFixed(1)),
    scriptDurationMs: Number((after.ScriptDuration * 1000).toFixed(1)),
    jsHeapMiB: Number((after.JSHeapUsedSize / 1024 / 1024).toFixed(1)),
    webglCanvases: pageState.webglCanvases,
    staticFrames: pageState.staticFrames,
    heading: pageState.heading,
  }
}

async function waitFor(cdp, expression, timeoutMs = 6000) {
  const started = Date.now()
  while (Date.now() - started < timeoutMs) {
    if (await evaluate(cdp, expression)) return true
    await delay(100)
  }
  return false
}

async function verifyDesktopRoute(cdp, network, path, readyExpression, screenshotName) {
  await navigate(cdp, network, path, 0)
  const ready = await waitFor(cdp, readyExpression)
  if (ready) await delay(3000)
  const pageState = await evaluate(cdp, `(() => ({
    canvasCount: document.querySelectorAll('canvas').length,
    heading: document.querySelector('h1')?.getAttribute('aria-label')
      || document.querySelector('h1')?.textContent?.trim()
      || ''
  }))()`)
  const screenshot = await cdp.call('Page.captureScreenshot', { format: 'png' })
  const screenshotPath = join(screenshotDir, screenshotName)
  writeFileSync(screenshotPath, Buffer.from(screenshot.data, 'base64'))
  return {
    path,
    ready,
    threeRequested: network.summary().threeRequested,
    canvasCount: pageState.canvasCount,
    heading: pageState.heading,
    screenshotPath,
  }
}

let cdp
try {
  const target = await waitForDebugTarget()
  cdp = new CdpClient(target.webSocketDebuggerUrl)
  await cdp.connect()
  const network = new NetworkCollector(cdp)

  await Promise.all([
    cdp.call('Page.enable'),
    cdp.call('Network.enable'),
    cdp.call('Runtime.enable'),
    cdp.call('Performance.enable'),
  ])
  await cdp.call('Page.addScriptToEvaluateOnNewDocument', {
    source: `(() => {
      window.__marketPilotPerf = { longTasks: [] };
      try {
        new PerformanceObserver(list => {
          for (const entry of list.getEntries()) {
            window.__marketPilotPerf.longTasks.push({
              startTime: entry.startTime,
              duration: entry.duration,
            });
          }
        }).observe({ type: 'longtask', buffered: true });
      } catch {}
    })();`,
  })
  await cdp.call('Emulation.setEmulatedMedia', {
    features: [{ name: 'prefers-reduced-motion', value: 'no-preference' }],
  })
  await cdp.call('Emulation.setDeviceMetricsOverride', {
    width: 390,
    height: 844,
    deviceScaleFactor: 1,
    mobile: true,
  })
  await cdp.call('Emulation.setCPUThrottlingRate', { rate: 4 })
  await cdp.call('Network.setCacheDisabled', { cacheDisabled: true })

  const mobile = []
  for (const path of ['/faq', '/solutions', '/tech']) {
    mobile.push(await measureMobileRoute(cdp, network, path))
  }

  const byPath = Object.fromEntries(mobile.map(result => [result.path, result]))
  const acceptance = {
    solutionsNoThree: !byPath['/solutions'].threeRequested,
    techNoThree: !byPath['/tech'].threeRequested,
    solutionsLongTasks: byPath['/solutions'].longTaskCount <= 3,
    techLongTasks: byPath['/tech'].longTaskCount <= 3,
    solutionsLongestTask: byPath['/solutions'].longestTaskMs <= 300,
    techLongestTask: byPath['/tech'].longestTaskMs <= 300,
    solutionsTransfer: byPath['/solutions'].totalBytes < 1024 * 1024,
    techTransfer: byPath['/tech'].totalBytes < 800 * 1024,
    faqTaskDuration: byPath['/faq'].taskDurationMs < 2796,
  }

  await cdp.call('Emulation.setDeviceMetricsOverride', {
    width: 1440,
    height: 900,
    deviceScaleFactor: 1,
    mobile: false,
  })
  await cdp.call('Emulation.setCPUThrottlingRate', { rate: 1 })

  const desktop = [
    await verifyDesktopRoute(
      cdp,
      network,
      '/solutions',
      `document.querySelector('.sol-webgl-stage')?.classList.contains('is-ready') === true`,
      'solutions-desktop.png',
    ),
    await verifyDesktopRoute(
      cdp,
      network,
      '/tech',
      `document.querySelector('img[src*="particle-face-target"]')?.nextElementSibling?.querySelector('canvas') != null`,
      'tech-desktop.png',
    ),
  ]

  console.log(JSON.stringify({
    setup: {
      chrome: chromePath,
      viewport: '390x844',
      cpuSlowdown: 4,
      cacheDisabled: true,
      observationMs: 6000,
    },
    mobile,
    acceptance,
    allAcceptanceTargetsPassed: Object.values(acceptance).every(Boolean),
    desktop,
  }, null, 2))
} finally {
  cdp?.close()
  chrome.kill()
  await delay(250)
  rmSync(profileDir, { recursive: true, force: true })
}
