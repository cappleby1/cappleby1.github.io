// The site's high contrast setting, applied before the first paint (its own file so the page's security policy can block inline scripts).
try { if (localStorage.getItem('catos-hc') === '1') document.documentElement.classList.add('hc'); } catch (e) {}
