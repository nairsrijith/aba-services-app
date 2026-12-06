(function () {
  const controls = document.querySelectorAll('.directory-inactive-checkbox');
  if (!controls.length) return;

  const storageKey = 'aba.showInactiveRecords';
  const url = new URL(window.location.href);
  const queryValue = url.searchParams.get('show_inactive');
  let storedValue = null;

  try {
    storedValue = window.localStorage.getItem(storageKey);
  } catch (error) {
    console.warn('Unable to read the inactive filter preference from browser storage.', error);
  }

  let showInactive;
  if (storedValue === '1' || storedValue === '0') {
    showInactive = storedValue === '1';
  } else {
    showInactive = queryValue === '1';
    try {
      window.localStorage.setItem(storageKey, showInactive ? '1' : '0');
    } catch (error) {
      console.warn('Unable to save the inactive filter preference to browser storage.', error);
    }
  }

  const queryShowsInactive = queryValue === '1';
  if ((queryValue !== null && queryShowsInactive !== showInactive) || (queryValue === null && showInactive)) {
    if (showInactive) {
      url.searchParams.set('show_inactive', '1');
    } else {
      url.searchParams.delete('show_inactive');
    }
    window.location.replace(url.href);
    return;
  }

  controls.forEach(function (control) {
    control.checked = showInactive;
  });

  document.addEventListener('change', function (event) {
    const control = event.target;
    if (!(control instanceof HTMLInputElement) || !control.matches('.directory-inactive-checkbox')) return;

    try {
      window.localStorage.setItem(storageKey, control.checked ? '1' : '0');
    } catch (error) {
      console.warn('Unable to save the inactive filter preference to browser storage.', error);
    }
  }, true);
})();
