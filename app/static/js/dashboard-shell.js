document.addEventListener('DOMContentLoaded', function () {
  const sidebar = document.getElementById('appSidebar');
  const sidebarToggle = document.getElementById('appSidebarToggle');
  const mobileMenuButton = document.getElementById('appMobileMenuBtn');
  const sidebarOverlay = document.getElementById('appSidebarOverlay');
  const profileMenu = document.getElementById('appProfileMenu');
  const profileButton = document.getElementById('appProfileMenuButton');

  if (localStorage.getItem('sidebar-closed') === 'true' && window.innerWidth > 992) {
    document.body.classList.add('sidebar-collapsed');
  }

  function closeMobileSidebar() {
    if (!sidebar) return;
    sidebar.classList.remove('mobile-open');
    if (mobileMenuButton) mobileMenuButton.setAttribute('aria-expanded', 'false');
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
  }

  sidebarToggle?.addEventListener('click', toggleSidebar);
  mobileMenuButton?.addEventListener('click', toggleSidebar);
  sidebarOverlay?.addEventListener('click', closeMobileSidebar);

  sidebar?.querySelectorAll('.app-has-submenu > .app-nav-link').forEach(function (link) {
    link.addEventListener('click', function (event) {
      event.preventDefault();
      const item = link.parentElement;
      if (!item) return;
      const isOpen = item.classList.toggle('open');
      link.setAttribute('aria-expanded', String(isOpen));
    });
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
