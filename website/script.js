const copyButton = document.querySelector(".copy-button");
const command =
  'git clone https://github.com/kaijennissen/koding-agent && cd koding-agent\n' +
  "uv sync\n" +
  'uv run koding-agent -p "list the files in this repo" -t 10';

copyButton?.addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(command);
    copyButton.textContent = "copied ✓";
    window.setTimeout(() => {
      copyButton.textContent = "copy commands";
    }, 1600);
  } catch {
    copyButton.textContent = "select to copy";
  }
});

const modeContent = {
  tui: {
    label: "01 / TUI",
    heading: "Conversation and evidence, side by side.",
    copy: "An interactive Textual workspace with live tool status. Press Tab to hide the tools, Ctrl+N to start over, and Ctrl+J to add a line.",
  },
  headless: {
    label: "02 / Headless",
    heading: "One prompt in. One result out.",
    copy: "Run a bounded task with -p in scripts, automation, or CI. Progress goes to stdout and model failures exit non-zero.",
  },
  plain: {
    label: "03 / Plain",
    heading: "The original line-by-line conversation.",
    copy: "A lightweight REPL for low-friction sessions. Use /new to reset the model history without restarting the process.",
  },
};

document.querySelectorAll("[data-mode]").forEach((tab) => {
  tab.addEventListener("click", () => {
    const mode = modeContent[tab.dataset.mode];
    if (!mode) return;

    document.querySelectorAll("[data-mode]").forEach((item) => {
      item.setAttribute("aria-selected", String(item === tab));
    });
    document.querySelector(".mode-name").textContent = mode.label;
    document.querySelector(".interface-description h3").textContent = mode.heading;
    document.querySelector(".mode-copy").textContent = mode.copy;
  });
});
