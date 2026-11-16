/** Review presentation only: never changes candidates, counts, or exclusion rules. */
export type ExpressionView='expression'|'numeric'
export type ExpressionOrder='recap'|'count'
export type ReviewEvidence={source:string;kind:string;value:number|string}
export type ExpressionCandidate={word:string;count:number;evidence?:ReviewEvidence[];variants?:{text:string;count:number}[]}

export function expressionView(word:string):ExpressionView{
 return /^\p{Decimal_Number}+$/u.test(word.trim())?'numeric':'expression'
}
function observed(row:ExpressionCandidate,kind:string){
 return Math.max(0,...(row.evidence||[]).filter(item=>item.kind===kind).map(item=>typeof item.value==='number'&&Number.isFinite(item.value)?item.value:0))
}
function saturated(value:number,cap:number){return Math.min(1,Math.log1p(Math.max(0,value))/Math.log1p(cap))}
/** Every positive term saturates. A one-day burst remains eligible at full count/sender support. */
export function recapScore(row:ExpressionCandidate,count:number){
 const length=Array.from(row.word).length
 return 2.6*saturated(count,512)+1.8*saturated(observed(row,'senders'),64)
  +.8*saturated(observed(row,'days'),180)+.8*saturated(observed(row,'reuse_episodes'),180)
  +.15*Math.min(1,Math.max(0,length-2)/3)
  +.35*saturated(new Set((row.variants||[]).map(item=>item.text)).size,4)
  -(observed(row,'review_stopword')?2:0)
}
function trigrams(word:string){const chars=Array.from(word.toLocaleLowerCase());return new Set(chars.slice(0,-2).map((_,i)=>chars.slice(i,i+3).join('')))}
function similarity(a:Set<string>,b:Set<string>){if(a.size<3||b.size<3)return 0;let shared=0;for(const gram of a)if(b.has(gram))shared++;const dice=2*shared/(a.size+b.size);return dice>=.6?dice:0}
export function orderExpressions<T extends ExpressionCandidate>(rows:readonly T[],order:ExpressionOrder,countFor:(row:T)=>number|null):T[]{
 const count=(row:T)=>countFor(row)??-1
 const byCount=(a:T,b:T)=>count(b)-count(a)||a.word.localeCompare(b.word,'zh-CN')
 if(order==='count')return [...rows].sort(byCount)
 const remaining=rows.map(row=>({row,score:recapScore(row,Math.max(0,count(row))),grams:trigrams(row.word),spellings:new Set([row.word,...(row.variants||[]).map(item=>item.text)])}))
 remaining.sort((a,b)=>b.score-a.score||byCount(a.row,b.row))
 const result:T[]=[],recent:typeof remaining=[]
 // Only diversify the first two pages; the remainder retains its bounded base score.
 // Similarity adjusts position only. It never asserts equivalence or merges rows.
 while(remaining.length&&result.length<80){
  let best=0,bestScore=-Infinity
  for(let i=0;i<remaining.length;i++){
   const item=remaining[i]!,overlap=Math.max(0,...recent.map(prior=>{
    // Exact saved spelling overlap is stronger presentation evidence than a
    // shared topic. It still changes order only, never identities or counts.
    const shared=[...item.spellings].some(text=>prior.spellings.has(text))
    return Math.max(shared?.8:0,similarity(item.grams,prior.grams))
   }))
   const score=item.score-1.2*overlap
   if(score>bestScore){best=i;bestScore=score}
  }
  const [chosen]=remaining.splice(best,1);result.push(chosen!.row);recent.push(chosen!);if(recent.length>12)recent.shift()
 }
 return [...result,...remaining.map(item=>item.row)]
}
