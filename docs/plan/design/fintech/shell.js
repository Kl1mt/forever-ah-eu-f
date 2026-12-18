/* Mockup only: the navigation, top bar and phone tab bar, written once for both pages. */
(function () {
  const P = {
    today: '<circle cx="12" cy="12" r="9"/><path d="M8 12.5l3 3 5-6.5"/>', market: '<path d="M5 20V11M12 20V4M19 20v-7"/>',
    flips: '<path d="M4 8h15l-3-3M20 16H5l3 3"/>', craft: '<path d="M14 4l6 6-3 3-6-6zM11.5 9.5L4 17l3 3 7.5-7.5"/>',
    inv: '<path d="M3 8l9-5 9 5v8l-9 5-9-5zM3 8l9 5 9-5M12 13v8"/>', bell: '<path d="M6 16v-5a6 6 0 0112 0v5l2 2H4zM10 21h4"/>',
    help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 115 0c0 1.6-2.5 2-2.5 4M12 17h.01"/>',
    set: '<path d="M4 7h9M19 7h1M4 17h1M11 17h9"/><circle cx="16" cy="7" r="2.5"/><circle cx="8" cy="17" r="2.5"/>',
    sys: '<path d="M3 12h4l3-8 4 16 3-8h4"/>', users: '<circle cx="9" cy="8" r="3.5"/><path d="M3 20c0-3.5 2.5-6 6-6s6 2.5 6 6M17 5a3.5 3.5 0 010 6M21 20c0-2.4-1-4.4-3-5.4"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>', more: '<circle cx="5" cy="12" r="1.3"/><circle cx="12" cy="12" r="1.3"/><circle cx="19" cy="12" r="1.3"/>',
    copy: '<rect x="8" y="8" width="12" height="12" rx="2.5"/><path d="M16 8V6a2 2 0 00-2-2H6a2 2 0 00-2 2v8a2 2 0 002 2h2"/>', eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  };
  const ico = (window.ico = (k) => '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true">' + P[k] + "</svg>");
  const on = document.body.dataset.page;
  const a = (k, icon, label, href, extra) => '<a href="' + (href || "#") + '"' + (on === k ? ' class="on" aria-current="page"' : "") + ">" + ico(icon) + label + (extra || "") + "</a>";
  const brand = '<div class="brand"><b>F</b>Forever AH</div>';
  document.getElementById("nav").innerHTML = brand +
    a("dashboard", "today", "Dashboard", "dashboard.html") + a("market", "market", "Market") + a("flips", "flips", "Flips") + a("crafting", "craft", "Crafting") +
    a("inventory", "inv", "Inventory") + a("alerts", "bell", "Alerts") + a("help", "help", "Help", "#", '<i class="dot" title="What\'s new"></i>') + a("settings", "set", "Settings") +
    "<h6>Admin</h6>" + a("system", "sys", "System") + a("users", "users", "Users") +
    '<div class="me"><i>A</i><div>admin<span>Signed in</span></div></div>';
  document.getElementById("top").innerHTML = (matchMedia("(max-width:760px)").matches ? brand : "") +
    '<button class="search" aria-label="Search items and pages">' + ico("search") + "<span>Search items and pages</span><kbd>Ctrl K</kbd></button>" +
    '<div class="age"><span class="next">next snapshot in about 48 min</span><span class="badge">Alliance 12 min old</span></div>';
  document.getElementById("tabbar").innerHTML = a("dashboard", "today", "Today", "dashboard.html") + a("item", "market", "Market", "item.html") + a("flips", "flips", "Flips") + a("inventory", "inv", "Inventory") + a("more", "more", "More");
  /* a full-page screenshot would paint the fixed bar across the middle of the page: put it at the end for the capture */
  if (navigator.webdriver) document.getElementById("tabbar").classList.add("static");
  window.meter = (c) => '<span class="meter" title="Confidence ' + Math.round(c * 100) + '%">' + [0, 1, 2, 3, 4].map((i) => '<i' + (c * 5 > i + 0.4 ? ' class="f"' : "") + "></i>").join("") + "<em>" + Math.round(c * 100) + "%</em></span>";
  window.tile = (o) => '<span class="tile q-' + o.quality + '" aria-hidden="true">' + o.name[0] + "</span>";
})();
