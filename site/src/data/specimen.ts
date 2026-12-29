export const invented = '0NP7T4KA3R1000017';
export const weights = [8,7,6,5,4,3,2,10,0,9,8,7,6,5,4,3,2] as const;
const values: Record<string,number> = {
  A:1, B:2, C:3, D:4, E:5, F:6, G:7, H:8,
  J:1, K:2, L:3, M:4, N:5, P:7, R:9,
  S:2, T:3, U:4, V:5, W:6, X:7, Y:8, Z:9
};
export function calculate(input: string) {
  const trimmed=input.trim();
  if (!/^[A-HJ-NPR-Z0-9]{17}$/i.test(trimmed)) return null;
  const vin = trimmed.toUpperCase();
  const cells = [...vin].map((letter,i)=>{
    const value = Number.isNaN(Number(letter)) ? values[letter] : Number(letter);
    return {letter,value,weight:weights[i],product:value*weights[i]};
  });
  const sum = cells.reduce((total,cell)=>total+cell.product,0);
  const remainder = sum % 11;
  const digit = remainder === 10 ? 'X' : String(remainder);
  return {cells,sum,remainder,digit,matches:digit===vin[8]};
}
