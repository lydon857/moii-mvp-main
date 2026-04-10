import axios from 'axios'

// 修改为你的服务器地址
const BASE_URL = 'https://your-server.com'

/**
 * 上传音频文件（MP3 Blob）
 * @param {Blob}   blob       音频 Blob
 * @param {number} duration   录音时长（秒）
 * @param {string} filename   文件名，默认 recording.mp3
 * @returns {Promise}         后台返回的数据
 */
export async function uploadAudio(blob, duration, filename = 'recording.mp3') {
  const formData = new FormData()
  formData.append('file', blob, filename)
  formData.append('duration', duration)

  const res = await axios.post(`${BASE_URL}/api/voice/upload`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return res.data
}
