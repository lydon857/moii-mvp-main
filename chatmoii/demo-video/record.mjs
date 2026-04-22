/**
 * MOII Agent HUD 演示录屏脚本
 * 使用 Puppeteer 自动化浏览器，逐帧截图，最后用 ffmpeg 合成视频
 */
import puppeteer from 'puppeteer'
import { execSync } from 'child_process'
import fs from 'fs'
import path from 'path'
import { fileURLToPath } from 'url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const FRAMES_DIR = path.join(__dirname, 'frames')
const AUDIO_DIR = path.join(__dirname, 'audio')
const OUTPUT = path.join(__dirname, 'moii-demo.mp4')
const HTML_PATH = path.resolve(__dirname, '..', 'agent-ui-preview.html')

const FPS = 15
const WIDTH = 1280
const HEIGHT = 720

// 清理和创建目录
if (fs.existsSync(FRAMES_DIR)) fs.rmSync(FRAMES_DIR, { recursive: true })
if (fs.existsSync(AUDIO_DIR)) fs.rmSync(AUDIO_DIR, { recursive: true })
fs.mkdirSync(FRAMES_DIR, { recursive: true })
fs.mkdirSync(AUDIO_DIR, { recursive: true })

// ── 旁白脚本 ──
const narration = [
  {
    id: 'intro',
    text: '这是MOII，，，电竞馆智能桌面助手。它常驻屏幕右下角，随时待命。用户可以通过桌面语音机器人，或屏幕上的命令栏与它交互。',
    duration: 10,
  },
  {
    id: 'food',
    text: '当用户说，来份黄焖鸡。MOII会自动接管桌面，打开浏览器，搜索外卖，选择商家。涉及消费的操作，会弹出确认卡片，等待用户确认后才下单。操作完成后，屏幕会闪烁反馈，桌面语音机器人同步播报结果。',
    duration: 22,
  },
  {
    id: 'game',
    text: '用户说，帮我开LOL。MOII自动找到游戏图标，双击启动，自动登录账号，加载游戏大厅。整个过程无需用户动手。',
    duration: 13,
  },
  {
    id: 'robot',
    text: '桌面语音机器人是MOII的物理入口。用户对着机器人说话，屏幕端同步响应。机器人拾音时徽章变紫色，播报时变青色。两端始终保持同步。',
    duration: 13,
  },
  {
    id: 'qa',
    text: '对于知识类问题，，，比如WiFi密码多少，MOII不会接管桌面，而是直接用气泡回答，同时桌面机器人语音播报。轻量、不打扰。',
    duration: 12,
  },
  {
    id: 'proactive',
    text: '优秀的助手不只是等命令。MOII会主动提醒：久坐两小时提示休息，余额不足时弹出充值建议。提醒通过桌面机器人同步播报。',
    duration: 13,
  },
  {
    id: 'mini',
    text: '打游戏时，MOII自动缩成迷你模式，不挡视野。但遇到重要通知，比如外卖到了，会短暂展开提醒，然后自动缩回。',
    duration: 12,
  },
  {
    id: 'outro',
    text: '这就是MOII，，，你的电竞馆AI管家。语音驱动，桌面接管，软硬联动。让每一位玩家专注游戏，其他交给MOII。',
    duration: 10,
  },
]

// ── 1. 生成旁白音频 ──
console.log('🎙️ 生成旁白音频...')
for (const seg of narration) {
  const audioFile = path.join(AUDIO_DIR, `${seg.id}.aiff`)
  // macOS say: Tingting 是中文普通话女声
  execSync(`say -v Tingting -r 180 -o "${audioFile}" "${seg.text}"`)
  // 转为 wav 方便后续合并
  const wavFile = path.join(AUDIO_DIR, `${seg.id}.wav`)
  execSync(`ffmpeg -y -i "${audioFile}" -ar 44100 -ac 1 "${wavFile}" 2>/dev/null`)
  fs.unlinkSync(audioFile)
  console.log(`  ✓ ${seg.id}.wav`)
}

// ── 2. 用 Puppeteer 录制每个场景 ──
console.log('\n📹 启动浏览器录制...')

const browser = await puppeteer.launch({
  headless: true,
  args: [`--window-size=${WIDTH},${HEIGHT}`],
})

const page = await browser.newPage()
await page.setViewport({ width: WIDTH, height: HEIGHT })
await page.goto(`file://${HTML_PATH}`, { waitUntil: 'networkidle0' })
await new Promise(r => setTimeout(r, 1000))

let frameCount = 0

async function captureFrames(durationSec, opts = {}) {
  const totalFrames = durationSec * FPS
  const interval = 1000 / FPS
  // 确认卡片自动点击的时间点（录制开始后第 N 秒后自动确认）
  const autoConfirmAt = opts.autoConfirmAt || -1
  const autoConfirmFrame = autoConfirmAt * FPS
  for (let i = 0; i < totalFrames; i++) {
    // 到了自动确认时间 → 点击确认按钮
    if (autoConfirmAt > 0 && i === autoConfirmFrame) {
      await page.evaluate(() => {
        if (typeof confirmAction === 'function') confirmAction('ok')
      })
      console.log('    ✓ 自动点击确认')
    }
    const fname = String(frameCount).padStart(6, '0') + '.png'
    await page.screenshot({ path: path.join(FRAMES_DIR, fname) })
    frameCount++
    await new Promise(r => setTimeout(r, interval))
  }
}

// 场景录制函数
async function recordScene(sceneId, durationSec, opts = {}) {
  console.log(`  🎬 录制场景: ${sceneId} (${durationSec}s)`)
  await page.evaluate((scene) => {
    if (typeof runScene === 'function') runScene(scene)
  }, sceneId)
  await new Promise(r => setTimeout(r, 300))
  await captureFrames(durationSec, opts)
}

// ── 录制各场景 ──

// 片头: 待机态
console.log('  🎬 录制片头: idle')
await captureFrames(narration[0].duration)

// 点外卖 — 确认卡约在 ~12s 出现，给 2s 展示后自动确认
await recordScene('food', narration[1].duration, { autoConfirmAt: 14 })

// 开LOL — 无确认
await recordScene('game', narration[2].duration)

// 语音机器人联动 — 确认卡约在 ~5s 出现
await recordScene('robot', narration[3].duration, { autoConfirmAt: 7 })

// 知识问答 — 无确认
await recordScene('qa', narration[4].duration)

// 主动提醒 — 确认卡约在 ~8s 出现
await recordScene('proactive', narration[5].duration, { autoConfirmAt: 10 })

// 迷你模式 — 无确认
await recordScene('mini', narration[6].duration)

// 片尾: 回到待机
await recordScene('idle', narration[7].duration)

await browser.close()
console.log(`\n✅ 共录制 ${frameCount} 帧`)

// ── 3. 合并所有旁白音频 ──
console.log('\n🔊 合并旁白音频...')
const audioList = narration.map(s => path.join(AUDIO_DIR, `${s.id}.wav`))
const concatFile = path.join(AUDIO_DIR, 'concat.txt')
fs.writeFileSync(concatFile, audioList.map(f => `file '${f}'`).join('\n'))
const mergedAudio = path.join(AUDIO_DIR, 'narration.wav')
execSync(`ffmpeg -y -f concat -safe 0 -i "${concatFile}" -c copy "${mergedAudio}" 2>/dev/null`)
console.log('  ✓ narration.wav')

// ── 4. 合成最终视频 ──
console.log('\n🎥 合成视频...')
execSync(`ffmpeg -y \
  -framerate ${FPS} -i "${FRAMES_DIR}/%06d.png" \
  -i "${mergedAudio}" \
  -c:v libx264 -preset medium -crf 23 -pix_fmt yuv420p \
  -c:a aac -b:a 128k \
  -shortest \
  "${OUTPUT}" 2>/dev/null`)

console.log(`\n🎉 视频生成完成: ${OUTPUT}`)

// 获取视频信息
const info = execSync(`ffprobe -v error -show_entries format=duration,size -of default=noprint_wrappers=1 "${OUTPUT}" 2>&1`).toString()
console.log(info)
