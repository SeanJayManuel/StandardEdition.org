// Starts both daily runs on time. GitHub's own schedule started them hours late,
// which put the evening run on the next UTC date (docs/decisions/0001-two-editions-a-day.md).
const WORKFLOW = "https://api.github.com/repos/SeanJayManuel/StandardEdition.org/actions/workflows/nightly.yml/dispatches";
// A run takes 10 to 17 minutes, so these publish by about 6 am and 5 pm Eastern.
const START_HOURS = [5, 16];

export function isStartTime(time) {
  const hour = new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", hour: "numeric", hourCycle: "h23" }).format(time);
  return START_HOURS.includes(Number(hour));
}

export async function startRun(token, pause = 5000) {
  let problem;
  for (let attempt = 1; attempt <= 3; attempt++) {
    if (attempt > 1) await new Promise((done) => setTimeout(done, pause));
    try {
      const response = await fetch(WORKFLOW, {
        method: "POST",
        headers: {
          accept: "application/vnd.github+json",
          authorization: "Bearer " + token,
          "content-type": "application/json",
          "user-agent": "standard-edition-timer",
          "x-github-api-version": "2022-11-28",
        },
        body: JSON.stringify({ ref: "main" }),
        signal: AbortSignal.timeout(15000),
      });
      if (response.ok) return attempt;
      problem = "GitHub answered " + response.status;
      if (response.status < 500 && response.status !== 429) break;  // a bad token won't fix itself
    } catch (error) {
      problem = String(error);
    }
  }
  throw new Error("Couldn't start the edition run: " + problem);
}

export default {
  async scheduled(controller, env) {
    if (!isStartTime(controller.scheduledTime)) return;
    const attempt = await startRun(env.GITHUB_TOKEN);
    console.log(JSON.stringify({ message: "edition run started", attempt }));
  },
};
