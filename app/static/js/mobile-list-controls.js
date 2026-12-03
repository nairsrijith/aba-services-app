document.addEventListener('DOMContentLoaded', function () {
  const controls = document.querySelectorAll('details.mobile-list-controls');
  const mobileViewport = window.matchMedia('(max-width: 760px)');

  function syncControls() {
    controls.forEach(function (control) {
      control.open = !mobileViewport.matches;
    });
  }

  syncControls();
  mobileViewport.addEventListener('change', syncControls);
});
