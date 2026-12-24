document.addEventListener('DOMContentLoaded', function () {
  const sidebar = document.getElementById('appSidebar');
  const sidebarToggle = document.getElementById('appSidebarToggle');
  const mobileMenuButton = document.getElementById('appMobileMenuBtn');
  const sidebarOverlay = document.getElementById('appSidebarOverlay');
  const sidebarBody = sidebar?.querySelector('.app-sidebar-body');
  const selectionIndicator = sidebarBody?.querySelector('.app-nav-selection-indicator');
  const profileMenu = document.getElementById('appProfileMenu');
  const profileButton = document.getElementById('appProfileMenuButton');
  let pendingNavigationTimer = null;

  if (localStorage.getItem('sidebar-closed') === 'true' && window.innerWidth > 992) {
    document.body.classList.add('sidebar-collapsed');
  }

  function closeMobileSidebar() {
    if (!sidebar) return;
    sidebar.classList.remove('mobile-open');
    if (mobileMenuButton) mobileMenuButton.setAttribute('aria-expanded', 'false');
  }

  function positionSelectionIndicator(link, animate) {
    if (!sidebarBody || !selectionIndicator || !link) return false;

    const bodyRect = sidebarBody.getBoundingClientRect();
    const linkRect = link.getBoundingClientRect();
    if (!animate) selectionIndicator.style.transition = 'none';

    selectionIndicator.style.top = `${linkRect.top - bodyRect.top + sidebarBody.scrollTop}px`;
    selectionIndicator.style.left = `${linkRect.left - bodyRect.left + sidebarBody.scrollLeft}px`;
    selectionIndicator.style.width = `${linkRect.width}px`;
    selectionIndicator.style.height = `${linkRect.height}px`;
    selectionIndicator.classList.add('is-ready');
    sidebarBody.classList.add('has-selection-indicator');

    if (!animate) {
      selectionIndicator.offsetHeight;
      selectionIndicator.style.removeProperty('transition');
    }

    return true;
  }

  function toggleSidebar() {
    if (!sidebar) return;
    if (window.innerWidth <= 992) {
      const isOpen = sidebar.classList.toggle('mobile-open');
      if (mobileMenuButton) mobileMenuButton.setAttribute('aria-expanded', String(isOpen));
      return;
    }

    const isCollapsed = document.body.classList.toggle('sidebar-collapsed');
    localStorage.setItem('sidebar-closed', String(isCollapsed));

    const activeNavigationLink = sidebar.querySelector('.app-nav-item.active > .app-nav-link');
    if (activeNavigationLink) positionSelectionIndicator(activeNavigationLink, true);
  }

  sidebar?.addEventListener('transitionend', function (event) {
    if (event.target !== sidebar || event.propertyName !== 'width') return;
    const activeNavigationLink = sidebar.querySelector('.app-nav-item.active > .app-nav-link');
    if (activeNavigationLink) positionSelectionIndicator(activeNavigationLink, false);
  });

  sidebarToggle?.addEventListener('click', toggleSidebar);
  mobileMenuButton?.addEventListener('click', toggleSidebar);
  sidebarOverlay?.addEventListener('click', closeMobileSidebar);

  const activeNavigationLink = sidebar?.querySelector('.app-nav-item.active > .app-nav-link');
  if (activeNavigationLink) positionSelectionIndicator(activeNavigationLink, false);

  sidebarBody?.addEventListener('click', function (event) {
    if (event.defaultPrevented || event.button !== 0 ||
        event.metaKey || event.ctrlKey || event.shiftKey || event.altKey ||
        window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      return;
    }

    const target = event.target instanceof Element ? event.target : null;
    const clickedLink = target?.closest('a');
    if (!clickedLink || clickedLink.target && clickedLink.target !== '_self' ||
        clickedLink.hasAttribute('download')) {
      return;
    }

    const targetLink = clickedLink.matches('.app-nav-link') ? clickedLink : null;
    if (!targetLink || !selectionIndicator) return;

    const destination = new URL(clickedLink.href, window.location.href);
    if (destination.origin !== window.location.origin ||
        (destination.pathname === window.location.pathname &&
         destination.search === window.location.search) ||
        destination.href === window.location.href) {
      return;
    }

    event.preventDefault();
    if (pendingNavigationTimer) window.clearTimeout(pendingNavigationTimer);
    sidebarBody.classList.add('is-transitioning');
    positionSelectionIndicator(targetLink, true);
    pendingNavigationTimer = window.setTimeout(function () {
      window.location.assign(destination.href);
    }, 240);
  });

  profileButton?.addEventListener('click', function () {
    if (!profileMenu) return;
    const isOpen = profileMenu.classList.toggle('open');
    profileButton.setAttribute('aria-expanded', String(isOpen));
  });

  document.addEventListener('click', function (event) {
    if (profileMenu && !profileMenu.contains(event.target)) {
      profileMenu.classList.remove('open');
      profileButton?.setAttribute('aria-expanded', 'false');
    }

    if (window.innerWidth <= 992 && sidebar?.classList.contains('mobile-open') &&
        !sidebar.contains(event.target) && !mobileMenuButton?.contains(event.target)) {
      closeMobileSidebar();
    }
  });

  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape') {
      closeMobileSidebar();
      profileMenu?.classList.remove('open');
      profileButton?.setAttribute('aria-expanded', 'false');
    }
  });

  window.addEventListener('resize', function () {
    if (window.innerWidth > 992) {
      closeMobileSidebar();
      document.body.classList.toggle('sidebar-collapsed', localStorage.getItem('sidebar-closed') === 'true');
    } else {
      document.body.classList.remove('sidebar-collapsed');
    }
  });
});
