(() => {
  const dataElement = document.getElementById('employeeMonthlyChartData');
  if (!dataElement || typeof Chart === 'undefined') return;

  const data = JSON.parse(dataElement.textContent);
  let revealProgress = 0;
  const revealPlugin = {
    id: 'employeeProgressiveLineReveal',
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
  const currencyValue = value => `CAD ${Number(value || 0).toLocaleString('en-CA', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2
  })}`;
  const numberValue = value => Number(value).toLocaleString('en-CA', {
    maximumFractionDigits: 0
  });
  const definitions = [
    {
      canvasId: 'employeeSessionCountChart',
      datasets: [{
        dataKey: 'session_counts',
        label: 'Sessions',
        color: '#606e30',
        backgroundColor: 'rgba(96, 110, 48, 0.12)'
      }],
      tooltipValue: value => `${numberValue(value || 0)} sessions`,
      axisValue: numberValue
    },
    {
      canvasId: 'employeeSessionHoursChart',
      datasets: [{
        dataKey: 'session_hours',
        label: 'Session hours',
        color: '#17a2b8',
        backgroundColor: 'rgba(23, 162, 184, 0.12)'
      }],
      tooltipValue: value => `${Number(value || 0).toFixed(2)} hours`,
      axisValue: value => Number(value).toLocaleString('en-CA', { maximumFractionDigits: 1 })
    },
    {
      canvasId: 'employeePayChart',
      datasets: [{
        dataKey: 'employee_paid',
        label: 'Pay',
        color: '#d48717',
        backgroundColor: 'rgba(212, 135, 23, 0.12)'
      }],
      tooltipValue: currencyValue,
      axisValue: value => `$${Number(value).toLocaleString('en-CA', { maximumFractionDigits: 0 })}`
    },
    {
      canvasId: 'employeeIncomeChart',
      datasets: [
        {
          dataKey: 'organization_income',
          label: 'Invoiced to Client',
          color: '#d48717',
          backgroundColor: 'rgba(212, 135, 23, 0.12)'
        },
        {
          dataKey: 'employee_paid',
          label: 'Paid to employee',
          color: '#606e30',
          backgroundColor: 'rgba(96, 110, 48, 0.12)'
        }
      ],
      tooltipValue: currencyValue,
      axisValue: value => `$${Number(value).toLocaleString('en-CA', { maximumFractionDigits: 0 })}`
    }
  ];

  const charts = definitions.map(definition => {
    const canvas = document.getElementById(definition.canvasId);
    if (!canvas) return null;

    return new Chart(canvas, {
      type: 'line',
      plugins: [revealPlugin],
      data: {
        labels: data.labels,
        datasets: definition.datasets.map(dataset => ({
          label: dataset.label,
          data: data[dataset.dataKey],
          borderColor: dataset.color,
          backgroundColor: dataset.backgroundColor,
          borderWidth: 2,
          fill: true,
          tension: 0.3,
          pointRadius: 0,
          pointHoverRadius: 0,
          pointHitRadius: 8
        }))
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        interaction: {
          intersect: false,
          mode: 'index'
        },
        plugins: {
          legend: {
            display: definition.datasets.length > 1,
            labels: {
              usePointStyle: true,
              pointStyle: 'line',
              boxWidth: 24
            }
          },
          tooltip: {
            callbacks: {
              label: context => `${context.dataset.label}: ${definition.tooltipValue(context.raw)}`
            }
          }
        },
        scales: {
          x: {
            grid: {
              display: false
            },
            ticks: {
              autoSkip: true,
              maxTicksLimit: 6,
              maxRotation: 0
            }
          },
          y: {
            beginAtZero: true,
            ticks: {
              maxTicksLimit: 5,
              callback: definition.axisValue
            }
          }
        }
      }
    });
  }).filter(Boolean);

  if (charts.length) {
    const revealDuration = 1800;
    const revealStart = performance.now();
    function animateReveal(timestamp) {
      const linearProgress = Math.min((timestamp - revealStart) / revealDuration, 1);
      revealProgress = linearProgress < 0.5
        ? 4 * Math.pow(linearProgress, 3)
        : 1 - Math.pow(-2 * linearProgress + 2, 3) / 2;
      charts.forEach(chart => chart.draw());
      if (linearProgress < 1) requestAnimationFrame(animateReveal);
    }
    requestAnimationFrame(animateReveal);
  }

  const updateTheme = () => {
    const textColor = getComputedStyle(document.body).color;
    const isDarkMode = document.documentElement.classList.contains('dark-mode')
      || document.body.classList.contains('dark-mode');
    const gridColor = isDarkMode ? 'rgba(255, 255, 255, 0.1)' : 'rgba(15, 23, 42, 0.1)';

    charts.forEach(chart => {
      chart.options.color = textColor;
      chart.options.scales.x.ticks.color = textColor;
      chart.options.scales.y.ticks.color = textColor;
      chart.options.scales.x.grid.color = gridColor;
      chart.options.scales.y.grid.color = gridColor;
      chart.update('none');
    });
  };

  const themeObserver = new MutationObserver(updateTheme);
  themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] });
  themeObserver.observe(document.body, { attributes: true, attributeFilter: ['class'] });
  updateTheme();
})();
