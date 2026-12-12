const URL_HOSTS = new Set([
  "youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be",
  "instagram.com", "www.instagram.com", "instagr.am", "www.instagr.am",
]);

async function telegramMessage(env, chatId, text) {
  const response = await fetch(
    `https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/sendMessage`,
    {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ chat_id: chatId, text }),
    },
  );
  if (!response.ok) {
    console.error("Telegram sendMessage failed:", response.status);
  }
}

function extractAllowedUrl(text) {
  const match = text.match(/https?:\/\/[^\s<>]+/i);
  if (!match) return null;

  // Remove common trailing punctuation copied with a URL.
  const candidate = match[0].replace(/[),.!?]+$/, "");
  let parsed;
  try {
    parsed = new URL(candidate);
  } catch {
    return null;
  }

  if (parsed.protocol !== "https:" && parsed.protocol !== "http:") return null;
  if (!URL_HOSTS.has(parsed.hostname.toLowerCase())) return null;
  return parsed.toString();
}

export default {
  async fetch(request, env) {
    if (request.method !== "POST") {
      return new Response("Method Not Allowed", { status: 405 });
    }

    const suppliedSecret = request.headers.get("X-Telegram-Bot-Api-Secret-Token");
    if (!suppliedSecret || suppliedSecret !== env.TELEGRAM_WEBHOOK_SECRET) {
      return new Response("Unauthorized", { status: 401 });
    }

    let update;
    try {
      update = await request.json();
    } catch {
      return new Response("Bad Request", { status: 400 });
    }

    const message = update.message;
    if (!message?.chat?.id || !message?.from?.id) {
      return new Response("OK");
    }

    const chatId = String(message.chat.id);
    const userId = String(message.from.id);

    // Fail closed: configure this with your own Telegram numeric user ID.
    if (!env.ALLOWED_TELEGRAM_USER_ID || userId !== String(env.ALLOWED_TELEGRAM_USER_ID)) {
      await telegramMessage(env, chatId, "Sorry, this bot is private.");
      return new Response("OK");
    }

    const text = message.text || message.caption || "";
    if (text.startsWith("/start") || text.startsWith("/help")) {
      await telegramMessage(
        env,
        chatId,
        "Send me a public YouTube Shorts or Instagram Reel link. I'll return a 9:16 MP4.",
      );
      return new Response("OK");
    }

    const videoUrl = extractAllowedUrl(text);
    if (!videoUrl) {
      await telegramMessage(env, chatId, "Please send a valid YouTube or Instagram video URL.");
      return new Response("OK");
    }

    const dispatchResponse = await fetch(
      `https://api.github.com/repos/${env.GITHUB_REPOSITORY}/dispatches`,
      {
        method: "POST",
        headers: {
          "Accept": "application/vnd.github+json",
          "Authorization": `Bearer ${env.GITHUB_TOKEN}`,
          "X-GitHub-Api-Version": "2022-11-28",
          "User-Agent": "reel-automation-worker",
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          event_type: "process_video",
          client_payload: {
            url: videoUrl,
            chat_id: chatId,
            message_id: message.message_id,
          },
        }),
      },
    );

    if (!dispatchResponse.ok) {
      const details = await dispatchResponse.text();
      console.error("GitHub dispatch failed:", dispatchResponse.status, details);
      await telegramMessage(env, chatId, "I couldn't start the processing job. Please try again later.");
      return new Response("GitHub dispatch failed", { status: 502 });
    }

    await telegramMessage(env, chatId, "📥 Link received. Your video is queued for processing.");
    return new Response("OK");
  },
};
