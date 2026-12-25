// Makes the whole page smaller when it is too large for the window, so that nothing needs scrolling.
"use strict";

const SMALLEST = 60; // percent. In a window that needs less, the texts would be too small to read
const WIDE = matchMedia("(min-width: 1100px)"); // as in style.css. A narrow window always scrolls
let percent = 100;
let fittedFor = "";
let tooSmall = false; // a window in which nothing fits. Trying again would scroll it to the top

function setSize(to, height) {
  percent = to;
  document.documentElement.style.setProperty("--fit", to / 100);
  document.documentElement.style.setProperty("--height", height ? `${(height * 100) / to}px` : "auto");
}

// The window's height. Whoever zooms in with the browser wants larger texts, so for them the page
// may be higher than the window by as much. Borders alone make a window less than 5% wider.
function room() {
  const zoom = outerWidth / innerWidth;
  return innerHeight * (zoom > 1.05 ? zoom : 1);
}

// What is too tall for main would lie under the dials, and the page itself would not be any larger.
function fits(height) {
  const page = document.documentElement;
  const main = document.querySelector("main");
  return page.scrollHeight <= Math.ceil(height) && page.scrollWidth <= innerWidth
    && main.scrollHeight <= main.clientHeight && main.scrollWidth <= main.clientWidth;
}

// Call it after each change of the page. Nothing is painted before it is done. The page becomes
// smaller at once, but larger only with another view, extra line or window, so that it does not
// jump with every line of text.
function fit() {
  if (!WIDE.matches) {
    setSize(100, 0);
    fittedFor = "";
    return;
  }
  const height = room();
  const parts = [...document.querySelectorAll("main > section, #warnings, #recording, #quiet")].filter((part) => !part.hidden);
  const now = [innerWidth, height, ...parts.map((part) => part.id)].join(" ");
  if (now !== fittedFor) {
    setSize(100, height);
    tooSmall = false;
  }
  fittedFor = now;
  if (tooSmall || fits(height)) return;
  let [low, high] = [SMALLEST - 1, percent]; // the first is taken to fit, the second does not
  while (high - low > 1) {
    const middle = Math.floor((low + high) / 2);
    setSize(middle, height);
    if (fits(height)) low = middle;
    else high = middle;
  }
  tooSmall = low < SMALLEST;
  if (tooSmall) setSize(100, 0); // it scrolls instead
  else setSize(low, height);
}

addEventListener("resize", fit);
