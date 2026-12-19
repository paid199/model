/**
 * Weekly Paycheck Budget: Google Sheets helper.
 *
 * Install once: Extensions ▸ Apps Script ▸ paste this whole file ▸ Save ▸ choose "setup" ▸ Run.
 * Then reload the spreadsheet. A "Budget" menu appears in the top bar.
 *
 *  • setup: turns the Paid columns into real checkboxes and draws the charts.
 *  • Save this week to History: copies the THIS WEEK row into the Weekly History log
 *    (saving the same week again updates its row, never duplicates it).
 *  • Start new week: saves, clears last week's entries, unticks Paid boxes, moves the dates on 7 days.
 */

const CFG = {
  "budget": "Weekly Budget",
  "history": "Weekly History",
  "monthly": "Monthly Overview",
  "paidRanges": [
    "N19:N29",
    "R45:R49"
  ],
  "clearRanges": [
    "B7",
    "C7:D7",
    "E7:F7",
    "D19:E24",
    "M19:M29",
    "O19:O29",
    "O45:O49"
  ],
  "purchaseRanges": [
    "B68:H107",
    "K68:R107"
  ],
  "dates": {
    "start": "B7",
    "end": "C7",
    "pay": "E7"
  },
  "liveRow": "B6:AB6",
  "logRange": "B10:AB113",
  "placeholders": [
    [
      "Weekly Budget",
      "N10"
    ],
    [
      "Weekly Budget",
      "L58"
    ],
    [
      "Monthly Overview",
      "F31"
    ]
  ],
  "colors": {
    "bg": "#1F2140",
    "text": "#D9DAE8",
    "muted": "#8F92B3",
    "grid": "#343754",
    "alloc": [
      "#F39A91",
      "#F7C3BC",
      "#F6DF85",
      "#C99AEF",
      "#8E92C9",
      "#E3C7F7",
      "#C8E99A"
    ],
    "budget": "#8E92C9",
    "coral": "#F39A91",
    "mint": "#C8E99A",
    "yellow": "#F6DF85"
  },
  "charts": {
    "donut": {
      "range": "J6:K13",
      "row": 6,
      "col": 13,
      "w": 614,
      "h": 302
    },
    "bar": {
      "range": "B28:D39",
      "row": 54,
      "col": 10,
      "w": 1007,
      "h": 318
    },
    "monthly": {
      "ranges": [
        "B7:B19",
        "D7:D19",
        "K7:K19",
        "G7:G19"
      ],
      "row": 24,
      "col": 2,
      "w": 1213,
      "h": 336
    }
  }
};

function onOpen() {
  SpreadsheetApp.getUi()
    .createMenu('Budget')
    .addItem('Start new week…', 'startNewWeek')
    .addItem('Save this week to History', 'saveWeekFromMenu')
    .addSeparator()
    .addItem('Clear purchases only', 'clearPurchases')
    .addItem('Uncheck all Paid boxes', 'uncheckAll')
    .addSeparator()
    .addItem('Redraw checkboxes & charts', 'setup')
    .addToUi();
}

// ── Setup ────────────────────────────────────────────────────────────────────
function setup() {
  const ss = SpreadsheetApp.getActive();
  const budget = ss.getSheetByName(CFG.budget);
  if (!budget) throw new Error('Sheet "' + CFG.budget + '" not found. Keep the original tab names.');

  // Real checkboxes, keeping any boxes that are already ticked.
  CFG.paidRanges.forEach(function (a1) {
    const range = budget.getRange(a1);
    const ticked = range.getValues().map(function (row) {
      return row.map(function (v) { return v === true || v === 'TRUE' || v === '☑'; });
    });
    range.insertCheckboxes();
    range.setValues(ticked);
    range.setFontColor(CFG.colors.muted).setFontSize(12).setHorizontalAlignment('center');
  });

  // Clear the "chart appears after setup" notes.
  CFG.placeholders.forEach(function (p) {
    const sh = ss.getSheetByName(p[0]);
    if (sh) sh.getRange(p[1]).clearContent();
  });

  drawCharts_(ss);
  onOpen();
  ss.toast('Checkboxes and charts are ready. Use the Budget menu each payday.', 'Budget', 6);
}

function textStyle_(color, size) {
  return { color: color, fontName: 'Arial', fontSize: size || 10 };
}

function drawCharts_(ss) {
  const c = CFG.colors;
  const budget = ss.getSheetByName(CFG.budget);
  const monthly = ss.getSheetByName(CFG.monthly);
  [budget, monthly].forEach(function (sh) {
    if (sh) sh.getCharts().forEach(function (ch) { sh.removeChart(ch); });
  });

  const d = CFG.charts.donut;
  budget.insertChart(budget.newChart()
    .setChartType(Charts.ChartType.PIE)
    .addRange(budget.getRange(d.range))
    .setPosition(d.row, d.col, 2, 2)
    .setOption('pieHole', 0.6)
    .setOption('colors', c.alloc)
    .setOption('pieSliceBorderColor', c.bg)
    .setOption('pieSliceText', 'none')
    .setOption('backgroundColor', c.bg)
    .setOption('legend', { position: 'right', alignment: 'center', textStyle: textStyle_(c.text, 10) })
    .setOption('tooltip', { text: 'both' })
    .setOption('chartArea', { left: 16, top: 12, width: '58%', height: '88%' })
    .setOption('width', d.w).setOption('height', d.h)
    .build());

  const b = CFG.charts.bar;
  budget.insertChart(budget.newChart()
    .setChartType(Charts.ChartType.BAR)
    .addRange(budget.getRange(b.range))
    .setPosition(b.row, b.col, 2, 2)
    .setOption('colors', [c.budget, c.coral])
    .setOption('backgroundColor', c.bg)
    .setOption('legend', { position: 'top', textStyle: textStyle_(c.text, 9) })
    .setOption('hAxis', { textStyle: textStyle_(c.muted, 9), gridlines: { color: c.grid }, format: '$#,##0', baselineColor: c.grid })
    .setOption('vAxis', { textStyle: textStyle_(c.text, 9) })
    .setOption('bar', { groupWidth: '62%' })
    .setOption('chartArea', { left: 150, top: 30, width: '72%', height: '82%' })
    .setOption('width', b.w).setOption('height', b.h)
    .build());

  if (monthly) {
    const m = CFG.charts.monthly;
    const builder = monthly.newChart()
      .setChartType(Charts.ChartType.COLUMN)
      .setPosition(m.row, m.col, 2, 2)
      .setOption('colors', [c.mint, c.coral, c.yellow])
      .setOption('backgroundColor', c.bg)
      .setOption('legend', { position: 'top', textStyle: textStyle_(c.text, 9) })
      .setOption('hAxis', { textStyle: textStyle_(c.text, 9), format: 'MMM' })
      .setOption('vAxis', { textStyle: textStyle_(c.muted, 9), gridlines: { color: c.grid }, format: '$#,##0', baselineColor: c.grid })
      .setOption('chartArea', { left: 70, top: 36, width: '88%', height: '78%' })
      .setOption('width', m.w).setOption('height', m.h);
    m.ranges.forEach(function (a1) { builder.addRange(monthly.getRange(a1)); });
    monthly.insertChart(builder.build());
  }
}

// ── Weekly actions ───────────────────────────────────────────────────────────
function saveWeekFromMenu() {
  if (saveWeek_()) SpreadsheetApp.getActive().toast('This week is saved in Weekly History.', 'Budget', 5);
}

/** Copies the live THIS WEEK row into the log. Returns true on success. */
function saveWeek_() {
  const ss = SpreadsheetApp.getActive();
  const ui = SpreadsheetApp.getUi();
  const hist = ss.getSheetByName(CFG.history);
  SpreadsheetApp.flush();
  const live = hist.getRange(CFG.liveRow).getValues()[0];
  if (!(live[0] instanceof Date)) {
    ui.alert('Enter the Week beginning date on the Weekly Budget tab first.');
    return false;
  }
  const log = hist.getRange(CFG.logRange);
  const rows = log.getValues();
  let target = -1;
  for (let i = 0; i < rows.length; i++) {        // same week already saved → update it
    const v = rows[i][0];
    if (v instanceof Date && sameDay_(v, live[0])) { target = i; break; }
  }
  if (target < 0) {
    for (let i = 0; i < rows.length; i++) {      // otherwise the first empty row
      if (rows[i][0] === '' || rows[i][0] === 0) { target = i; break; }
    }
  }
  if (target < 0) {
    ui.alert('The Weekly History log is full. Insert more rows above its last row, then try again.');
    return false;
  }
  hist.getRange(log.getRow() + target, log.getColumn(), 1, live.length).setValues([live]);
  return true;
}

function startNewWeek() {
  const ui = SpreadsheetApp.getUi();
  const answer = ui.alert('Start a new week?',
    'This will:\n• save this week to Weekly History\n• clear dates, actual income, bill & debt payments, Paid boxes and purchases\n' +
    '• move the dates forward 7 days\n\nYour names, budgets, goals and balances stay.', ui.ButtonSet.OK_CANCEL);
  if (answer !== ui.Button.OK) return;
  if (!saveWeek_()) return;

  const ss = SpreadsheetApp.getActive();
  const sh = ss.getSheetByName(CFG.budget);
  const start = sh.getRange(CFG.dates.start).getValue();
  const end = sh.getRange(CFG.dates.end).getValue();
  const pay = sh.getRange(CFG.dates.pay).getValue();

  CFG.clearRanges.concat(CFG.purchaseRanges).forEach(function (a1) { sh.getRange(a1).clearContent(); });
  uncheck_(sh);

  sh.getRange(CFG.dates.start).setValue(addDays_(start, 7));
  if (end instanceof Date) sh.getRange(CFG.dates.end).setValue(addDays_(end, 7));
  else sh.getRange(CFG.dates.end).setValue(addDays_(start, 13));
  if (pay instanceof Date) sh.getRange(CFG.dates.pay).setValue(addDays_(pay, 7));

  sh.activate();
  sh.getRange('D19').activate();   // Main paycheck › Actual received
  ss.toast('New week ready. Enter your paycheck in Main paycheck › Actual received.', 'Budget', 8);
}

function clearPurchases() {
  const ui = SpreadsheetApp.getUi();
  if (ui.alert('Clear the purchase log?', 'Every row of the Expense Tracker will be emptied.',
    ui.ButtonSet.OK_CANCEL) !== ui.Button.OK) return;
  const sh = SpreadsheetApp.getActive().getSheetByName(CFG.budget);
  CFG.purchaseRanges.forEach(function (a1) { sh.getRange(a1).clearContent(); });
}

function uncheckAll() {
  uncheck_(SpreadsheetApp.getActive().getSheetByName(CFG.budget));
}

function uncheck_(sh) {
  CFG.paidRanges.forEach(function (a1) { sh.getRange(a1).uncheck(); });
}

function addDays_(d, n) {
  const x = new Date(d.getTime());
  x.setDate(x.getDate() + n);
  return x;
}

function sameDay_(a, b) {
  return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
}
