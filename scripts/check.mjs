#!/usr/bin/env node
/**
 * Every automatic check of the project in one command, side by side (docs/plano-revisao-modelos.md, phase 3).
 *
 *   npm run check                  all of them
 *   npm run check -- pele poses    only these suites (see --list)
 *   npm run check -- --no-decode   the decoded meshes in assets/build are already those of the shipped model
 *   npm run check -- --jobs 2      how many at a time (default: one per processor, less one)
 *
 * The model checks read the meshes decoded from the shipped GLBs, so both are decoded first. They need Python 3 with
 * scripts/hybrid/requirements.txt. A suite fails when its command exits with an error; the last lines of its output are
 * shown then, the whole output is in assets/build/checks/logs.
 */
import { spawn } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const logs = path.join(root, "assets/build/checks/logs");
const node = [process.execPath, "--disable-warning=MODULE_TYPELESS_PACKAGE_JSON"];
const python = [process.env.PYTHON ?? "python3"];
const hybrid = (file) => `scripts/hybrid/${file}`;

/** suite -> what it checks and its commands (independent of each other). `model`: needs the decoded meshes. */
const SUITES = {
  codigo: { what: "lint e tipos", model: false, commands: [["npx", "next", "lint"], ["npx", "tsc", "--noEmit"]] },
  vistas: { what: "vistas: estruturas, rótulos, âncoras, poses e estados que existem", model: false, commands: [[...node, "scripts/app/check_views.mjs"]] },
  perguntas: { what: "autoavaliação: respostas iguais às das fichas, estruturas à vista, textos que cabem", model: false, commands: [[...node, "scripts/app/check_quiz.mjs"]] },
  historico: { what: "o modelo publicado é a última versão do histórico; cada malha do BodyParts3D 4.3 tem a sua regra; o arquivo da revisão por especialista vai e volta inteiro", model: false, commands: [[...python, hybrid("model_history.py"), "--check"], [...python, hybrid("select_bp3d43.py"), "--check"], [...node, "scripts/app/check_review.mjs"]] },
  mama: { what: "mapa da mama: o app contra o Python; mamilo e aréola sobre a pele", model: true, commands: [[...node, hybrid("check_breast_map.mjs")], [...python, hybrid("check_nipple_areola.py")]] },
  habito: { what: "hábito corporal: mapa do app e pele", model: true, commands: [[...node, hybrid("check_habitus_map.mjs")], [...python, hybrid("check_habitus.py")]] },
  marcos: { what: "marcos anatômicos dentro das faixas da literatura", model: true, commands: [[...python, hybrid("check_landmarks.py")]] },
  vasos: { what: "vasos e nervos fora dos músculos e ossos que não atravessam", model: true, commands: [[...python, hybrid("check_courses.py")]] },
  fascias: { what: "fáscias sobre os músculos que cobrem, nos dois lados, no computador e no celular", model: true, commands: [[...python, hybrid("check_fasciae.py")]] },
  pele: { what: "pele: dobras, frestas e formas da mama", model: true, commands: [[...python, hybrid("check_skin.py")], [...node, hybrid("check_skin_app.mjs")]] },
  palpacao: { what: "palpação e régua na pele: superfícies conhecidas, marcos palpáveis, costelas em ordem", model: true, commands: [[...node, "scripts/app/check_palpation.mjs"]] },
  desenho: { what: "desenho na pele: comparação em mm, marcações das cirurgias, pele operada sem emendas", model: true, commands: [[...node, "scripts/app/check_drawing.mjs"]] },
  passos: { what: "passos da mamoplastia: pele sem rasgos nem dobras", model: true, commands: [[...python, hybrid("check_steps.py")]] },
  poses: { what: "poses do braço: ossos e músculos, pele fechada e lisa, nada através dela, vasos e nervos", model: true, commands: [[...python, hybrid("check_pose_muscles.py")], [...python, hybrid("check_pose_followers.py")], [...python, hybrid("check_pose_skin.py")]] },
  retalhos: { what: "retalhos: pedículo, ilha no defeito, espessuras", model: true, commands: [[...python, hybrid("check_flaps.py")]] },
};

const args = process.argv.slice(2);
if (args.includes("--list")) {
  for (const [name, suite] of Object.entries(SUITES)) console.log(`${name.padEnd(10)} ${suite.what}`);
  process.exit(0);
}
const jobsAt = args.indexOf("--jobs");
const jobs = Math.max(1, jobsAt >= 0 ? Number(args[jobsAt + 1]) : os.availableParallelism() - 1);
const names = args.filter((arg, i) => !arg.startsWith("--") && !(jobsAt >= 0 && i === jobsAt + 1));
const unknown = names.filter((name) => !SUITES[name]);
if (unknown.length) {
  console.error(`Não conheço: ${unknown.join(", ")}. Opções: ${Object.keys(SUITES).join(", ")}`);
  process.exit(2);
}
const chosen = names.length ? names : Object.keys(SUITES);

/** Runs a command; its output goes to a log. */
const run = (command, label) =>
  new Promise((resolve) => {
    const started = Date.now();
    const child = spawn(command[0], command.slice(1), { cwd: root, stdio: ["ignore", "pipe", "pipe"], env: { ...process.env, FORCE_COLOR: "0" } });
    let output = "";
    const keep = (chunk) => (output += chunk);
    child.stdout.on("data", keep);
    child.stderr.on("data", keep);
    const end = (code) => {
      writeFileSync(path.join(logs, `${label}.log`), output);
      resolve({ label, code, output, seconds: Math.round((Date.now() - started) / 1000) });
    };
    child.on("error", (error) => {
      output += `\n${error.message}\n`;
      end(1);
    });
    child.on("close", (code) => end(code ?? 1));
  });

const pool = async (tasks) => {
  const results = [];
  let next = 0;
  await Promise.all(
    Array.from({ length: Math.min(jobs, tasks.length) }, async () => {
      while (next < tasks.length) {
        const [command, label, suite] = tasks[next++];
        const result = { ...(await run(command, label)), suite };
        results.push(result);
        console.log(`${result.code === 0 ? "ok    " : "FALHOU"} ${label} (${result.seconds} s)`);
      }
    }),
  );
  return results;
};

mkdirSync(logs, { recursive: true });
if (!args.includes("--no-decode") && chosen.some((name) => SUITES[name].model)) {
  const decoded = await pool([
    [[...node, hybrid("decode_model.mjs")], "malhas"],
    [[...node, hybrid("decode_model.mjs"), "--mobile"], "malhas-celular"],
  ]);
  const failed = decoded.find((result) => result.code !== 0);
  if (failed) {
    console.error(failed.output.split("\n").slice(-15).join("\n"));
    process.exit(1);
  }
}
const tasks = chosen.flatMap((name) => SUITES[name].commands.map((command, i, all) => [command, all.length > 1 ? `${name}-${i + 1}` : name, name]));
const results = await pool(tasks);
const failed = results.filter((result) => result.code !== 0);
for (const result of failed) console.error(`\n--- ${result.label}: ${SUITES[result.suite].what}\n${result.output.trimEnd().split("\n").slice(-25).join("\n")}`);
console.log(`\n${results.length - failed.length} de ${results.length} conferências passaram${failed.length ? `; falharam: ${failed.map((result) => result.label).join(", ")}` : ""}.`);
process.exit(failed.length ? 1 : 0);
