(() => {
  const dataElement = document.getElementById("monthlyDashboardChartData");
  if (!dataElement) return;

  const data = JSON.parse(dataElement.textContent);
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const monthYearForm = document.querySelector(".month-year-filter");
  const chartGrid = document.querySelector(".monthly-chart-grid");
  const updateStatus = document.getElementById("monthlyChartUpdateStatus");
  const updateStatusMessage = updateStatus?.querySelector(".chart-update-status-message");
  const updateStatusLiveMessage = updateStatus?.querySelector(".chart-update-status-live-message");
  const refreshChartsButton = updateStatus?.querySelector(".chart-update-refresh");
  let activeRequest = null;
  let initialCollectionAnimationPending = false;

  const updateChartBusyState = () => {
    if (activeRequest || initialCollectionAnimationPending) {
      chartGrid?.setAttribute("aria-busy", "true");
    } else {
      chartGrid?.removeAttribute("aria-busy");
    }
  };

  const formatCurrency = amount => `$${(Number(amount) || 0).toFixed(2)}`;
  const monthNames = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const updateCardPeriodLabels = (month, year) => {
    const periodLabel = `${monthNames[Number(month) - 1]}-${year}`;
    document.querySelectorAll(".monthly-card-period").forEach(label => {
      label.textContent = periodLabel;
    });
  };
  const setUpdateStatus = (state, message = "", announce = true) => {
    if (!updateStatus || !updateStatusMessage || !updateStatusLiveMessage) return;
    updateStatus.hidden = state === "idle";
    updateStatus.classList.toggle("is-loading", state === "loading");
    updateStatus.classList.toggle("is-success", state === "success");
    updateStatus.classList.toggle("is-error", state === "error");
    updateStatusMessage.textContent = message;
    updateStatusLiveMessage.textContent = announce
      ? state === "loading"
        ? "Updating monthly charts."
        : state === "success"
          ? "Monthly charts updated. Refresh charts is available."
          : ""
      : "";
  };

  const updateCollection = chartData => {
    const totalInvoiced = Number(chartData.total_invoiced) || 0;
    const received = Number(chartData.received) || 0;
    const financialInvoiced = Number(chartData.financial_total_invoiced) || 0;
    const financialReceived = Number(chartData.financial_received) || 0;
    const financialPaid = Number(chartData.financial_paid) || 0;
    const financialEarning = Number(chartData.financial_earning) || 0;
    const totalValue = document.querySelector(".collection-total strong");
    const receivedValue = document.querySelector(".collection-values strong");
    const paidValue = document.getElementById("financialPaidValue");
    const earningValue = document.getElementById("financialEarningValue");
    const paidEarningFill = document.getElementById("paidEarningFill");
    const paidEarningTank = paidEarningFill?.parentElement;
    const paidLegend = paidEarningTank?.querySelector(".paid-segment-legend");
    const earningLegend = paidEarningTank?.querySelector(".earning-segment-legend");
    const hasUninvoicedAmount = financialInvoiced <= 0
      && (financialPaid > 0 || financialEarning > 0);

    if (totalValue) totalValue.textContent = formatCurrency(totalInvoiced);
    if (receivedValue) receivedValue.textContent = formatCurrency(received);
    if (paidValue) paidValue.textContent = formatCurrency(financialPaid);
    if (earningValue) earningValue.textContent = formatCurrency(financialEarning);
    if (paidLegend) paidLegend.hidden = financialPaid <= 0;
    if (earningLegend) earningLegend.hidden = financialEarning <= 0;
    paidEarningFill?.classList.toggle("is-uninvoiced", hasUninvoicedAmount);

    const compositionTotal = Math.max(financialReceived, financialPaid, 0);
    const paidShare = compositionTotal > 0
      ? Math.max(0, Math.min(financialPaid / compositionTotal, 1)) * 100
      : 0;
    paidEarningFill?.style.setProperty("--paid-share", `${paidShare}%`);

    const animateFill = (fill, fillPercent) => {
      if (!fill) return Promise.resolve();

      const targetHeight = fill.parentElement.clientHeight * fillPercent / 100;
      const heightChanged = Math.abs(fill.getBoundingClientRect().height - targetHeight) > 0.5;
      if (reducedMotion || !heightChanged) {
        fill.style.height = `${fillPercent}%`;
        return Promise.resolve();
      }

      return new Promise(resolve => {
        let timeoutId;
        const finish = () => {
          clearTimeout(timeoutId);
          fill.removeEventListener("transitionend", onTransitionEnd);
          resolve();
        };
        const onTransitionEnd = event => {
          if (event.target === fill && event.propertyName === "height") finish();
        };

        fill.addEventListener("transitionend", onTransitionEnd);
        timeoutId = window.setTimeout(finish, 3200);
        requestAnimationFrame(() => {
          fill.style.height = `${fillPercent}%`;
        });
      });
    };

    const fillPercent = totalInvoiced > 0
      ? Math.max(0, Math.min(received / totalInvoiced, 1)) * 100
      : 0;
    const amountToDisplay = Math.max(financialReceived, financialPaid, 0);
    const paidEarningPercent = financialInvoiced > 0
      ? Math.max(0, Math.min(amountToDisplay / financialInvoiced, 1)) * 100
      : hasUninvoicedAmount ? 100 : 0;
    const labelCenter = segmentCenter => Math.max(
      12,
      Math.min(88, 100 - paidEarningPercent * (100 - segmentCenter) / 100)
    );
    paidEarningTank?.style.setProperty(
      "--paid-center",
      `${labelCenter(100 - paidShare / 2)}%`
    );
    paidEarningTank?.style.setProperty(
      "--earning-center",
      `${labelCenter((100 - paidShare) / 2)}%`
    );
    return Promise.all([
      animateFill(document.getElementById("collectionFill"), fillPercent),
      animateFill(paidEarningFill, paidEarningPercent)
    ]);
  };

  const animateRankingBars = () => {
    document.querySelectorAll(".employee-ranking-list").forEach(list => {
      const rows = [...list.querySelectorAll(".employee-ranking-row")];
      const amounts = rows.map(row => Number(row.dataset.amount) || 0);
      const maximum = Math.max(...amounts, 0);

      rows.forEach(row => {
        const bar = row.querySelector(".employee-bar-fill");
        if (!bar) return;
        const width = maximum > 0 ? (Number(row.dataset.amount) / maximum) * 100 : 0;
        bar.style.width = "0%";
        if (reducedMotion) {
          bar.style.width = `${width}%`;
        } else {
          requestAnimationFrame(() => {
            requestAnimationFrame(() => {
              if (bar.isConnected) bar.style.width = `${width}%`;
            });
          });
        }
      });
    });
  };

  const renderRankingList = (listId, employees, emptyMessage, payoutList = false) => {
    const list = document.getElementById(listId);
    if (!list) return;

    list.replaceChildren();
    if (!employees.length) {
      const emptyState = document.createElement("p");
      emptyState.className = "chart-empty-state";
      emptyState.textContent = emptyMessage;
      list.append(emptyState);
      return;
    }

    employees.forEach(employee => {
      const row = document.createElement("div");
      row.className = "employee-ranking-row";
      row.dataset.amount = employee.amount;

      const avatar = document.createElement("span");
      avatar.className = "employee-ranking-avatar";
      avatar.setAttribute("aria-hidden", "true");
      avatar.append(document.createTextNode(employee.initials || ""));
      if (employee.profile_pic_url) {
        const photo = document.createElement("img");
        photo.className = "avatar-photo";
        photo.src = employee.profile_pic_url;
        photo.alt = "";
        photo.onerror = () => photo.remove();
        avatar.append(photo);
      }

      const statusDot = document.createElement("span");
      statusDot.classList.add(
        "employee-ranking-status-dot",
        employee.is_active ? "employee-ranking-status-active" : "employee-ranking-status-inactive"
      );
      avatar.append(statusDot);

      const details = document.createElement("div");
      details.className = "employee-ranking-details";

      const label = document.createElement("div");
      label.className = "employee-ranking-label";
      const name = document.createElement("span");
      name.textContent = employee.name;
      const amount = document.createElement("strong");
      amount.textContent = formatCurrency(employee.amount);
      label.append(name, amount);

      const track = document.createElement("div");
      track.className = "employee-bar-track";
      const fill = document.createElement("div");
      fill.className = payoutList
        ? "employee-bar-fill payout-bar-fill"
        : "employee-bar-fill";
      track.append(fill);
      details.append(label, track);
      row.append(avatar, details);
      list.append(row);
    });
  };

  const updatePeriodButtons = () => {
    if (!monthYearForm) return;
    const monthSelect = monthYearForm.querySelector('[name="month"]');
    const yearSelect = monthYearForm.querySelector('[name="year"]');
    const year = Number(yearSelect.value);
    const month = Number(monthSelect.value);
    const period = year * 12 + month - 1;
    const minPeriod = Number(monthYearForm.dataset.minYear) * 12;
    const maxPeriod = Number(monthYearForm.dataset.currentYear) * 12
      + Number(monthYearForm.dataset.currentMonth) - 1;

    monthYearForm.querySelector('[name="period_step"][value="-1"]').disabled = period <= minPeriod;
    monthYearForm.querySelector('[name="period_step"][value="1"]').disabled = period >= maxPeriod;
  };

  const loadChartData = async () => {
    if (!monthYearForm) return;
    if (activeRequest) activeRequest.abort();

    const restoreRefreshFocus = document.activeElement === refreshChartsButton;
    const controller = new AbortController();
    activeRequest = controller;
    updateChartBusyState();
    setUpdateStatus("loading");

    const monthSelect = monthYearForm.querySelector('[name="month"]');
    const yearSelect = monthYearForm.querySelector('[name="year"]');
    const url = new URL(monthYearForm.dataset.chartDataUrl, window.location.origin);
    url.searchParams.set("month", monthSelect.value);
    url.searchParams.set("year", yearSelect.value);

    try {
      const response = await fetch(url, {
        headers: { Accept: "application/json" },
        signal: controller.signal
      });
      const updatedData = await response.json();
      if (!response.ok) {
        throw new Error(updatedData.error || `Chart update failed (${response.status}).`);
      }
      if (activeRequest !== controller) return;

      updateCardPeriodLabels(monthSelect.value, yearSelect.value);
      const collectionUpdate = updateCollection(updatedData);
      renderRankingList(
        "topAnalystEarners",
        updatedData.top_analyst_earners,
        "No invoiced analyst earnings for this month."
      );
      renderRankingList(
        "topTherapistEarners",
        updatedData.top_therapist_earners,
        "No invoiced therapist earnings for this month."
      );
      renderRankingList(
        "topAnalystPayouts",
        updatedData.top_analyst_payouts,
        "No analyst payouts for this month.",
        true
      );
      renderRankingList(
        "topTherapistPayouts",
        updatedData.top_therapist_payouts,
        "No therapist payouts for this month.",
        true
      );
      animateRankingBars();

      const currentUrl = new URL(window.location.href);
      currentUrl.searchParams.set("month", monthSelect.value);
      currentUrl.searchParams.set("year", yearSelect.value);
      currentUrl.searchParams.delete("period_step");
      window.history.replaceState({}, "", currentUrl);
      await collectionUpdate;
      if (activeRequest !== controller) return;
      setUpdateStatus("success");
      if (restoreRefreshFocus) refreshChartsButton?.focus();
    } catch (error) {
      if (error.name === "AbortError") return;
      console.error("Unable to update monthly dashboard charts", error);
      setUpdateStatus("error", error.message || "Unable to update charts. Please try again.");
      if (restoreRefreshFocus) refreshChartsButton?.focus();
    } finally {
      if (activeRequest === controller) {
        activeRequest = null;
        updateChartBusyState();
      }
    }
  };

  refreshChartsButton?.addEventListener("click", loadChartData);

  if (monthYearForm) {
    const monthSelect = monthYearForm.querySelector('[name="month"]');
    const yearSelect = monthYearForm.querySelector('[name="year"]');
    const currentMonth = Number(monthYearForm.dataset.currentMonth);
    const currentYear = Number(monthYearForm.dataset.currentYear);
    const updateAvailableMonths = () => {
      [...monthSelect.options].forEach(option => {
        option.disabled = Number(yearSelect.value) === currentYear
          && Number(option.value) > currentMonth;
      });
      if (monthSelect.selectedOptions[0]?.disabled) {
        monthSelect.value = String(currentMonth);
      }
    };

    const stepPeriod = offset => {
      const target = new Date(
        Number(yearSelect.value),
        Number(monthSelect.value) - 1 + offset,
        1
      );
      const targetYear = target.getFullYear();
      const targetMonth = target.getMonth() + 1;
      const minYear = Number(monthYearForm.dataset.minYear);
      const maxPeriod = currentYear * 12 + currentMonth - 1;
      const targetPeriod = targetYear * 12 + targetMonth - 1;

      if (targetYear < minYear || targetPeriod > maxPeriod) return;
      yearSelect.value = String(targetYear);
      monthSelect.value = String(targetMonth);
      updateAvailableMonths();
      updatePeriodButtons();
      loadChartData();
    };

    monthSelect.addEventListener("change", () => {
      updatePeriodButtons();
      loadChartData();
    });
    yearSelect.addEventListener("change", () => {
      updateAvailableMonths();
      updatePeriodButtons();
      loadChartData();
    });
    monthYearForm.querySelectorAll('[name="period_step"]').forEach(button => {
      button.addEventListener("click", event => {
        event.preventDefault();
        stepPeriod(Number(button.value));
      });
    });
    monthYearForm.addEventListener("submit", event => event.preventDefault());
    updatePeriodButtons();
  }

  initialCollectionAnimationPending = true;
  updateChartBusyState();
  updateCollection(data).then(() => {
    initialCollectionAnimationPending = false;
    updateChartBusyState();
  });
  animateRankingBars();
  setUpdateStatus("success", "", false);
})();
