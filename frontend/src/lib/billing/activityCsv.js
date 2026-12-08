import { LIMITS, parseCsv } from './csv';

function validDate(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const date = new Date(`${value}T00:00:00Z`);
  return Number.isFinite(date.getTime())
    && date.toISOString().slice(0, 10) === value
    && Number(value.slice(0, 4)) >= 1900
    && Number(value.slice(0, 4)) <= 2199;
}

export async function readActivityFile(file) {
  if (!file || !file.name.toLowerCase().endsWith('.csv')) {
    throw new Error('Choose one activity CSV file.');
  }

  if (file.size > LIMITS.bytes) {
    throw new Error('The activity CSV must be 10 MB or smaller.');
  }

  const parsed = parseCsv(await file.text());
  const headers = parsed[0].cells.map(value => value.trim().toLowerCase());

  if (headers.length !== 2 || headers[0] !== 'date' || headers[1] !== 'orders') {
    throw new Error('Activity CSV must have exactly two columns: date,orders.');
  }

  const seen = new Set();
  const rows = parsed.slice(1).map(({ cells, line }) => {
    if (cells.length !== 2) {
      throw new Error(`Line ${line}: expected date and orders.`);
    }

    const date = cells[0].trim();
    const rawOrders = cells[1].trim();

    if (!validDate(date)) {
      throw new Error(`Line ${line}: date must be a real YYYY-MM-DD date.`);
    }

    if (!/^\d+$/.test(rawOrders) || !Number.isSafeInteger(Number(rawOrders))) {
      throw new Error(`Line ${line}: orders must be a non-negative whole number.`);
    }

    if (seen.has(date)) {
      throw new Error(`Line ${line}: duplicate activity date ${date}.`);
    }

    seen.add(date);
    return { date, orders: Number(rawOrders) };
  });

  return { name: file.name, rows };
}
