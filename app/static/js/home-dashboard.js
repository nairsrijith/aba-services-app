(() => {
  const dataElement = document.getElementById("financialChartData");
  const canvas = document.getElementById("earningsChart");
  if (!dataElement || !canvas || typeof Chart === "undefined") return;

  const data = JSON.parse(dataElement.textContent);
  let revealProgress = 0;
  const isDarkMode = () => (
    document.documentElement.classList.contains("dark-mode")
    || document.body.classList.contains("dark-mode")
  );
  const revealPlugin = {
    id: "progressiveLineReveal",
    beforeDatasetsDraw(chart) {
      const { ctx, chartArea } = chart;
      if (!chartArea) return;

      const revealWidth = (chartArea.right - chartArea.left) * revealProgress;
      ctx.save();
      ctx.beginPath();
      ctx.rect(chartArea.left, chartArea.top, revealWidth, chartArea.bottom - chartArea.top);
      ctx.clip();
    },
    afterDatasetsDraw(chart) {
      if (chart.chartArea) chart.ctx.restore();
    }
  };

  const chart = new Chart(canvas, {
    type: "line",
    plugins: [revealPlugin],
    data: {
      labels: data.labels,
      datasets: [
        {
          label: "Receivable",
          data: data.receivable,
          borderColor: "#17a2b8",
          backgroundColor: "rgba(23, 162, 184, 0.12)",
          fill: true,
          tension: 0.4
        },
        {
          label: "Received",
          data: data.received,
          borderColor: "#606e30",
          backgroundColor: "rgba(96, 110, 48, 0.12)",
          fill: true,
          tension: 0.4
        },
        {
          label: "Paid",
          data: data.paid,
          borderColor: "#b7410e",
          backgroundColor: "rgba(183, 65, 14, 0.12)",
          fill: true,
          tension: 0.4
        },
        {
          label: "Earning",
          data: data.earning,
          borderColor: "#d48717",
          backgroundColor: "rgba(212, 135, 23, 0.12)",
          fill: true,
          tension: 0.4
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      interaction: {
        intersect: false,
        mode: "index"
      },
      plugins: {
        legend: {
          display: false
        },
        tooltip: {
          callbacks: {
            label(context) {
              const amount = Number(context.raw || 0).toLocaleString("en-CA", {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2
              });
              return `${context.dataset.label}: CAD ${amount}`;
            }
          }
        }
      },
      scales: {
        x: {
          grid: {
            display: false
          }
        },
        y: {
          beginAtZero: true,
          ticks: {
            callback(value) {
              return Number(value).toLocaleString("en-CA", {
                maximumFractionDigits: 0
              });
            }
          }
        }
      }
    }
  });

  const revealDuration = 1800;
  const revealStart = performance.now();
  function animateReveal(timestamp) {
    const linearProgress = Math.min((timestamp - revealStart) / revealDuration, 1);
    revealProgress = linearProgress < 0.5
      ? 4 * Math.pow(linearProgress, 3)
      : 1 - Math.pow(-2 * linearProgress + 2, 3) / 2;
    chart.draw();
    if (linearProgress < 1) requestAnimationFrame(animateReveal);
  }
  requestAnimationFrame(animateReveal);

  const updateTheme = () => {
    const textColor = getComputedStyle(document.body).color;
    const gridColor = isDarkMode()
      ? "rgba(255, 255, 255, 0.1)"
      : "rgba(15, 23, 42, 0.1)";
    chart.options.color = textColor;
    chart.options.scales.x.ticks.color = textColor;
    chart.options.scales.y.ticks.color = textColor;
    chart.options.scales.x.grid.color = gridColor;
    chart.options.scales.y.grid.color = gridColor;
    chart.update("none");
  };

  const themeObserver = new MutationObserver(updateTheme);
  themeObserver.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ["class"]
  });
  themeObserver.observe(document.body, {
    attributes: true,
    attributeFilter: ["class"]
  });
  updateTheme();

  const downloadButton = document.getElementById("downloadFinancialReport");
  if (downloadButton) {
    downloadButton.addEventListener("click", () => {
      const rows = [
        ["Month", "Receivable (CAD)", "Received (CAD)", "Paid (CAD)", "Earning (CAD)"],
        ...data.labels.map((label, index) => [
          label,
          data.receivable[index],
          data.received[index],
          data.paid[index],
          data.earning[index]
        ])
      ];
      const csv = rows
        .map((row) => row.map((value) => `"${String(value ?? "").replaceAll('"', '""')}"`).join(","))
        .join("\r\n");
      const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = "financial-report.csv";
      link.click();
      URL.revokeObjectURL(url);
    });
  }
})();
