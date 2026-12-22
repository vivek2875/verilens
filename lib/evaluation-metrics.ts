export const CONFUSION_MATRIX = [
  { actual: 'Real', cells: [81, 19] },
  { actual: 'Fake', cells: [9, 91] },
] as const;

const [real, fake] = CONFUSION_MATRIX;
const total = real.cells[0] + real.cells[1] + fake.cells[0] + fake.cells[1];
const accuracy = (real.cells[0] + fake.cells[1]) / total;
const precision = fake.cells[1] / (fake.cells[1] + real.cells[1]);
const recall = fake.cells[1] / (fake.cells[1] + fake.cells[0]);
const f1 = (2 * precision * recall) / (precision + recall);

export const EVALUATION = { accuracy, precision, recall, f1, total };
export const percent = (value: number) => `${(value * 100).toFixed(1)}%`;
