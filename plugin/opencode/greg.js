// deadline-greg for opencode. A thin adapter: opencode's plugin hooks become the Claude Code hook events that
// scripts/greg_hook.py already handles, so the deadline logic lives in one place. Fails open, like the script.
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const DATA = path.join(process.env.XDG_DATA_HOME || path.join(os.homedir(), ".local/share"), "opencode", "deadline-greg");
const ESTIMATE = /Greg estimate:\s*\d+/;
const END_EVENTS = { "session.idle": "Stop", "session.error": "StopFailure", "session.deleted": "SessionEnd" };

// ponytail: sync, ~100 ms per call and only while a task runs. An async spawn lost the Stop payload when
// `opencode run` exits right after session.idle; go async with an awaited flush if the stall ever shows.
function hook(event, payload) {
  try {
    const r = spawnSync("python3", [path.join(ROOT, "scripts/greg_hook.py"), event, "opencode"], {
      input: JSON.stringify(payload), encoding: "utf8", timeout: 10000,
      env: { ...process.env, CLAUDE_PLUGIN_DATA: DATA } });
    return r.stdout?.trim() ? JSON.parse(r.stdout) : null;
  } catch {
    return null;
  }
}

const transcriptOf = (sid) => path.join(DATA, "opencode", `${String(sid).replace(/[^\w-]/g, "_")}.jsonl`);

// Claude-shaped lines, so the script's transcript scan counts tool calls and finds the estimate unchanged.
// They hold tool names and the estimate line only, never prompt or reply text.
function record(sid, model, block) {
  try {
    fs.mkdirSync(path.dirname(transcriptOf(sid)), { recursive: true });
    fs.appendFileSync(transcriptOf(sid), JSON.stringify({ type: "assistant", timestamp: new Date().toISOString(),
      message: { model, content: [block] } }) + "\n");
  } catch {}
}

export default {
  id: "deadline-greg",
  server: async ({ client, directory }) => {
    const context = {}; // session -> the running task's deadline line, sent in the system prompt
    const model = {};
    const fromCommand = new Set(); // the expanded /greg template arrives next through chat.message: not a new prompt
    const base = (sid) => ({ session_id: sid, cwd: directory, transcript_path: transcriptOf(sid) });
    const toast = (message) => client?.tui?.showToast({ body: { message, variant: "info" } })?.catch?.(() => {});

    // UserPromptSubmit. Returns Greg's own answer (stats, verdicts, usage) when no model turn should happen.
    async function prompt(sid, text) {
      const r = await hook("UserPromptSubmit", { ...base(sid), prompt: text });
      if (r?.decision === "block") return r.reason;
      context[sid] = r?.hookSpecificOutput?.additionalContext; // a plain prompt ends the task: cleared
      return null;
    }

    return {
      config: async (cfg) => {
        const skill = fs.readFileSync(path.join(ROOT, "skills/greg/SKILL.md"), "utf8");
        cfg.command = { ...cfg.command, greg: { description: "Give the agent a deadline: /greg 10m <task>",
          template: skill.replace(/^---[\s\S]*?---\s*/, "") } };
      },

      "command.execute.before": async (input) => {
        if (input.command !== "greg") return;
        const args = input.arguments.replace(/^"([\s\S]*)"$/, "$1"); // `opencode run --command` quotes them
        const answer = await prompt(input.sessionID, `/greg ${args}`.trim());
        if (answer) {
          toast(answer);
          throw new Error(answer); // cancels the model turn
        }
        fromCommand.add(input.sessionID);
      },

      "chat.message": async (input, output) => {
        model[input.sessionID] = input.model?.modelID;
        if (fromCommand.delete(input.sessionID)) return;
        const text = output.parts.filter((p) => p.type === "text" && !p.synthetic).map((p) => p.text).join("\n");
        await prompt(input.sessionID, text);
      },

      "experimental.chat.system.transform": async (input, output) => {
        if (context[input.sessionID]) output.system.push(context[input.sessionID]);
      },

      "tool.execute.before": async (input) => {
        const sid = input.sessionID;
        if (!context[sid]) return; // no running task: nothing to count or refuse
        record(sid, model[sid], { type: "tool_use", name: input.tool });
        const r = await hook("PreToolUse", { ...base(sid), tool_name: input.tool });
        if (r?.continue === false) client?.session?.abort({ path: { id: sid } })?.catch?.(() => {});
        const out = r?.hookSpecificOutput;
        if (out?.permissionDecision === "deny") throw new Error(out.permissionDecisionReason);
      },

      "tool.execute.after": async (input, output) => {
        if (!context[input.sessionID]) return;
        const r = await hook("PostToolUse", { ...base(input.sessionID), tool_name: input.tool });
        const left = r?.hookSpecificOutput?.additionalContext;
        if (left) output.output = `${output.output ?? ""}\n\n${left}`;
      },

      "experimental.text.complete": async (input, output) => {
        const m = context[input.sessionID] && ESTIMATE.exec(output.text || "");
        if (m) record(input.sessionID, model[input.sessionID], { type: "text", text: m[0] });
      },

      event: async ({ event }) => {
        const name = END_EVENTS[event.type];
        const sid = event.properties?.sessionID ?? event.properties?.info?.id;
        if (!name || !sid || !context[sid]) return;
        delete context[sid];
        const r = await hook(name, base(sid));
        try { fs.rmSync(transcriptOf(sid), { force: true }); } catch {}
        if (r?.systemMessage) toast(r.systemMessage);
      },
    };
  },
};
