module.exports = async function handler(req, res) {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'POST, OPTIONS');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type');

  if (req.method === 'OPTIONS') {
    return res.status(204).end();
  }

  if (req.method !== 'POST') {
    return res.status(405).json({ error: 'Method not allowed' });
  }

  const apiKey = process.env.DEEPSEEK_API_KEY;
  if (!apiKey) {
    return res.status(503).json({ error: 'DEEPSEEK_API_KEY is not configured' });
  }

  let body = {};
  try {
    body = typeof req.body === 'string' ? JSON.parse(req.body || '{}') : req.body || {};
  } catch (error) {
    return res.status(400).json({ error: 'Invalid JSON body' });
  }
  const message = String(body.message || '').trim();
  const history = Array.isArray(body.history) ? body.history : [];
  const systemPrompt = String(body.systemPrompt || '').trim();

  if (!message) {
    return res.status(400).json({ error: 'message is required' });
  }

  const messages = [
    {
      role: 'system',
      content: systemPrompt || '你是 MOII 官网的 AI 安装顾问，负责为网吧和电竞馆老板介绍产品并引导留下联系方式。'
    },
    ...history
      .filter((item) => item && ['user', 'assistant'].includes(item.role) && item.content)
      .slice(-8)
      .map((item) => ({
        role: item.role,
        content: String(item.content).slice(0, 800)
      })),
    {
      role: 'user',
      content: message.slice(0, 1000)
    }
  ];

  try {
    const response = await fetch('https://api.deepseek.com/chat/completions', {
      method: 'POST',
      headers: {
        'Authorization': `Bearer ${apiKey}`,
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        model: process.env.DEEPSEEK_MODEL || 'deepseek-chat',
        messages,
        temperature: 0.7,
        max_tokens: 420
      })
    });

    if (!response.ok) {
      const detail = await response.text();
      return res.status(response.status).json({ error: 'DeepSeek request failed', detail });
    }

    const data = await response.json();
    const reply = data && data.choices && data.choices[0] && data.choices[0].message
      ? data.choices[0].message.content
      : '';

    return res.status(200).json({ reply });
  } catch (error) {
    return res.status(500).json({ error: 'AI service error' });
  }
};
