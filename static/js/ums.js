(function () {
  const root = document.documentElement;
  let savedTheme = "light";
  try {
    savedTheme = window.localStorage.getItem("ums-theme") || "light";
  } catch (error) {
    savedTheme = "light";
  }

  const setTheme = (theme) => {
    root.dataset.theme = theme;
    document.querySelectorAll("[data-theme-toggle]").forEach((button) => {
      const icon = button.querySelector("i");
      if (icon) {
        icon.className = theme === "dark" ? "bi bi-sun" : "bi bi-moon";
      }
      button.setAttribute("aria-pressed", String(theme === "dark"));
    });
  };
  setTheme(savedTheme);

  document.querySelectorAll("[data-theme-toggle]").forEach((button) => {
    button.addEventListener("click", () => {
      const nextTheme = root.dataset.theme === "dark" ? "light" : "dark";
      setTheme(nextTheme);
      try {
        window.localStorage.setItem("ums-theme", nextTheme);
      } catch (error) {
        // The current page still uses the selected theme when storage is unavailable.
      }
    });
  });

  const sidebar = document.querySelector("#appSidebar");
  const scrim = document.querySelector("[data-sidebar-close]");
  const sidebarToggleButtons = document.querySelectorAll("[data-sidebar-toggle]");
  const mobileSidebar = window.matchMedia("(max-width: 820px)");
  let sidebarCollapsed = false;
  try {
    sidebarCollapsed = window.localStorage.getItem("ums-sidebar-collapsed") === "true";
  } catch (error) {
    sidebarCollapsed = false;
  }

  const updateSidebarToggle = (expanded, label, icon) => {
    sidebarToggleButtons.forEach((button) => {
      button.setAttribute("aria-expanded", String(expanded));
      button.setAttribute("aria-label", label);
      const buttonIcon = button.querySelector("i");
      if (buttonIcon) {
        buttonIcon.className = icon;
      }
    });
  };

  const setSidebarCollapsed = (collapsed, persist) => {
    sidebarCollapsed = collapsed;
    root.dataset.sidebarCollapsed = String(collapsed);
    updateSidebarToggle(
      !collapsed,
      collapsed ? "Expand sidebar" : "Collapse sidebar",
      collapsed ? "bi bi-layout-sidebar-inset" : "bi bi-list",
    );
    if (persist) {
      try {
        window.localStorage.setItem("ums-sidebar-collapsed", String(collapsed));
      } catch (error) {
        // The sidebar remains usable for this page when storage is unavailable.
      }
    }
  };

  const setMobileSidebarOpen = (open) => {
    sidebar?.classList.toggle("open", open);
    scrim?.classList.toggle("open", open);
    if (mobileSidebar.matches) {
      sidebar?.setAttribute("aria-hidden", String(!open));
      sidebar?.toggleAttribute("inert", !open);
    } else {
      sidebar?.removeAttribute("aria-hidden");
      sidebar?.removeAttribute("inert");
    }
    updateSidebarToggle(
      open,
      open ? "Close navigation" : "Open navigation",
      open ? "bi bi-x-lg" : "bi bi-list",
    );
  };

  setSidebarCollapsed(sidebarCollapsed, false);
  if (mobileSidebar.matches) {
    setMobileSidebarOpen(false);
  }
  sidebarToggleButtons.forEach((button) => {
    button.addEventListener("click", () => {
      if (mobileSidebar.matches) {
        setMobileSidebarOpen(!sidebar?.classList.contains("open"));
      } else {
        setSidebarCollapsed(!sidebarCollapsed, true);
      }
    });
  });
  scrim?.addEventListener("click", () => setMobileSidebarOpen(false));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && sidebar?.classList.contains("open")) {
      setMobileSidebarOpen(false);
      sidebarToggleButtons[0]?.focus();
    }
  });
  window.addEventListener("resize", () => {
    if (mobileSidebar.matches) {
      setMobileSidebarOpen(false);
    } else {
      setMobileSidebarOpen(false);
      setSidebarCollapsed(sidebarCollapsed, false);
    }
  });

  document.querySelectorAll(".profile-menu").forEach((menu) => {
    document.addEventListener("click", (event) => {
      if (!menu.contains(event.target)) {
        menu.open = false;
      }
    });
    menu.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        menu.open = false;
        menu.querySelector("summary")?.focus();
      }
    });
  });

  const accountType = document.querySelector("[data-account-type]");
  const organizationFields = document.querySelector("[data-organization-fields]");
  const organizationName = document.querySelector("#id_organization_name");
  const updateOrganizationFields = () => {
    const showOrganization = accountType?.value === "organization";
    if (organizationFields) {
      organizationFields.hidden = !showOrganization;
    }
    if (organizationName) {
      organizationName.required = Boolean(showOrganization);
    }
  };
  accountType?.addEventListener("change", updateOrganizationFields);
  updateOrganizationFields();
})();
