export default {
  async scheduled(controller, env, ctx) {
    ctx.waitUntil(triggerWatchdog(env, controller.scheduledTime));
  },
};

async function triggerWatchdog(env, scheduledTime) {
  if (!env.GITHUB_TOKEN) throw new Error("Missing GITHUB_TOKEN secret");
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Europe/Budapest",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date());
  const values = Object.fromEntries(parts.map((part) => [part.type, part.value]));
  const hour = Number(values.hour);
  const minute = Number(values.minute);

  // Cron runs every five minutes in UTC. This local-time guard handles CET/CEST.
  if (hour !== 6 || ![5, 15].includes(minute)) return;

  const response = await fetch(
    "https://api.github.com/repos/JayB951/Synapse/dispatches",
    {
      method: "POST",
      headers: {
        "Accept": "application/vnd.github+json",
        "Authorization": `Bearer ${env.GITHUB_TOKEN}`,
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
        "User-Agent": "world-shards-watchdog-cloudflare-timer",
      },
      body: JSON.stringify({
        event_type: "world-shards-watchdog-tick",
        client_payload: {
          source: "cloudflare-cron",
          local_time: `${values.hour}:${values.minute}`,
          scheduled_at: new Date(scheduledTime).toISOString(),
        },
      }),
    },
  );
  if (!response.ok) {
    throw new Error(`GitHub repository_dispatch failed: HTTP ${response.status} ${(await response.text()).slice(0, 500)}`);
  }
}
