const suiteScript = document.getElementById("suite-data");

if (suiteScript) {
  const suites = JSON.parse(suiteScript.textContent);
  const suiteSelect = document.querySelector("[data-suite-select]");
  const suiteVersionInput = document.getElementById("suite_version");
  const executorNameInput = document.getElementById("executor_name");
  const executorVersionSelect = document.getElementById("executor_version");

  const applySuite = (suiteName) => {
    const suite = suites.find((item) => item.name === suiteName);
    if (!suite) {
      return;
    }

    suiteVersionInput.value = suite.version;
    executorNameInput.value = suite.executor_name;
    executorVersionSelect.replaceChildren();

    Object.entries(suite.executor_versions).forEach(([version, description]) => {
      const option = document.createElement("option");
      option.value = version;
      option.textContent = `${version} — ${description}`;
      executorVersionSelect.appendChild(option);
    });
  };

  applySuite(suiteSelect.value);
  suiteSelect.addEventListener("change", (event) => applySuite(event.target.value));
}

const pollingSection = document.querySelector("[data-run-status]");
if (pollingSection) {
  const runStatus = pollingSection.dataset.runStatus;
  const pollMs = Number(pollingSection.dataset.pollMs || 2500);
  if (runStatus === "queued" || runStatus === "running") {
    window.setTimeout(() => window.location.reload(), pollMs);
  }
}
