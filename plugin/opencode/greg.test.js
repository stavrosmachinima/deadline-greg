// node --test plugin/opencode/  (runs the real greg_hook.py, so python3 must be on PATH)
import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "greg-oc-"));
process.env.XDG_DATA_HOME = tmp;
const { default: plugin } = await import("./greg.js");
const data = path.join(tmp, "opencode", "deadline-greg");
const lastLog = () => JSON.parse(fs.readFileSync(path.join(data, "log.jsonl"), "utf8").trim().split("\n").at(-1));
const SECRET = "SECRET-7f3a";

async function greg() {
  const toasts = [];
  const client = { tui: { showToast: async ({ body }) => toasts.push(body.message) }, session: { abort: async () => {} } };
  return { h: await plugin.server({ client, directory: `/w/${SECRET}` }), toasts };
}
const system = async (h, sid) => {
  const out = { system: [] };
  await h["experimental.chat.system.transform"]({ sessionID: sid }, out);
  return out.system.join("\n");
};
const say = (h, sid, text) => h["chat.message"]({ sessionID: sid, model: { modelID: "m-x" } },
  { parts: [{ type: "text", text }] });

test("/greg runs through opencode's hooks into the same log", async () => {
  const { h, toasts } = await greg();
  const cfg = {};
  await h.config(cfg);
  assert.match(cfg.command.greg.template, /Task: \$ARGUMENTS/);
  assert.doesNotMatch(cfg.command.greg.template, /^---/);

  await h["command.execute.before"]({ command: "greg", sessionID: "s1", arguments: "10m fix it" }, { parts: [] });
  await say(h, "s1", "The user set a deadline for this task. Task: 10m fix it"); // the expanded template
  assert.match(await system(h, "s1"), /Greg deadline .* 10 min after start/);

  await h["experimental.text.complete"]({ sessionID: "s1" }, { text: "Plan.\nGreg estimate: 4 tool calls" });
  await h["tool.execute.before"]({ tool: "bash", sessionID: "s1", callID: "c1" }, { args: {} });
  const out = { output: "ok" };
  await h["tool.execute.after"]({ tool: "bash", sessionID: "s1", callID: "c1" }, out);
  assert.match(out.output, /^ok\n\nGreg: 9m \d+s left\.$/);

  await h.event({ event: { type: "session.idle", properties: { sessionID: "s1" } } });
  assert.match(toasts.at(-1), /^Greg: \d+s, on time\. Was it done\? \/greg yes \| partly \| no$/);
  const line = lastLog();
  assert.deepEqual([line.agent, line.tool_calls, line.estimate_calls, line.model, line.end],
    ["opencode", 1, 4, "m-x", "done"]);
  assert.equal(await system(h, "s1"), "");
  assert.ok(!fs.existsSync(path.join(data, "opencode", "s1.jsonl")));

  // Greg answers these himself: the throw cancels the model turn, the toast shows the answer
  await assert.rejects(h["command.execute.before"]({ command: "greg", sessionID: "s1", arguments: '"stats"' },
    { parts: [] }), /Greg's books: 1 task, on time 100%/);
  await assert.rejects(h["command.execute.before"]({ command: "greg", sessionID: "s1", arguments: "yes" },
    { parts: [] }), /Greg noted it/);
  assert.equal(toasts.at(-1), "Greg noted it.");
});

test("a plain-English deadline starts a task, a plain prompt ends it, nothing private is kept", async () => {
  const { h } = await greg();
  await say(h, "s2", "fix the parser, you have 10 minutes");
  assert.match(await system(h, "s2"), /Greg estimate: N tool calls/);
  await say(h, "s2", "actually, stop");
  assert.equal(await system(h, "s2"), "");
  assert.equal(lastLog().end, "interrupted");
  await h["tool.execute.before"]({ tool: "bash", sessionID: "s2", callID: "c2" }, { args: {} }); // no task: no-op

  const files = fs.readdirSync(data, { recursive: true }).map((f) => path.join(data, f)).filter((f) => fs.statSync(f).isFile());
  for (const f of files) {
    const text = fs.readFileSync(f, "latin1");
    assert.ok(!text.includes(SECRET) && !text.includes("parser") && !text.includes("fix it"), f);
  }
});

test("past the deadline tool calls are refused; past the grace minute the turn is cut", async () => {
  const aborted = [];
  const client = { tui: { showToast: async () => {} }, session: { abort: async ({ path: p }) => aborted.push(p.id) } };
  const h = await plugin.server({ client, directory: "/w/x" });
  await say(h, "s3", "tidy the readme, you have 10 minutes");
  const state = path.join(data, "sessions", "s3.json");
  const moveDeadline = (secsAgo) => {
    const st = JSON.parse(fs.readFileSync(state, "utf8"));
    st.task.deadline = Date.now() / 1000 - secsAgo;
    fs.writeFileSync(state, JSON.stringify(st));
  };
  const call = () => h["tool.execute.before"]({ tool: "bash", sessionID: "s3", callID: "c" }, { args: {} });
  moveDeadline(5);
  await assert.rejects(call(), /Greg deadline .* has passed\. Greg now blocks every tool call\./);
  assert.deepEqual(aborted, []);
  moveDeadline(61);
  await assert.rejects(call(), /has passed/);
  assert.deepEqual(aborted, ["s3"]);
  assert.deepEqual([lastLog().end, lastLog().on_time, lastLog().after_deadline_calls], ["cut", false, 2]);
});
