/* Read the private map once at startup, without a server or external
 * decoder. Only large reviewed builds use this path. Shape names remain
 * data after expansion. No markup, executable text or network access.
 */
globalThis.readPlannerData = async function readPlannerData(source,status){
  "use strict";
  const data=JSON.parse(source.textContent);
  source.remove();
  if(!data.packedSurvey)return data;
  const part=data.packedSurvey;
  delete data.packedSurvey;
  const original=status.textContent;
  status.textContent="Opening terrain and obstacles…";
  status.hidden=false;
  try{
    if(part.format!=="deflate"||!Number.isSafeInteger(part.size)||part.size<=0||part.size>256*1024*1024||
       typeof part.payload!=="string"||part.payload.length>=part.size)
      throw Error("Invalid survey package");
    // Newer browsers decode directly to bytes. Keep a local fallback
    // for browsers with the standard streaming reader and atob only.
    const bytes=typeof Uint8Array.fromBase64==="function"?Uint8Array.fromBase64(part.payload):
      Uint8Array.from(atob(part.payload),c=>c.charCodeAt(0));
    part.payload=null;
    const stream=new Blob([bytes]).stream().pipeThrough(new DecompressionStream("deflate"));
    const reader=stream.getReader(),decoder=new TextDecoder("utf-8",{fatal:true});
    let count=0;
    const text=[];
    while(true){
      const {value,done}=await reader.read();
      if(done)break;
      count+=value.byteLength;
      if(count>part.size){
        await reader.cancel();
        throw Error("Survey exceeds the declared size");
      }
      text.push(decoder.decode(value,{stream:true}));
    }
    if(count!==part.size)throw Error("Incomplete local survey");
    text.push(decoder.decode());
    const layers=JSON.parse(text.join(""));
    if(!Array.isArray(layers)||layers.length!==2||layers.some(a=>!Array.isArray(a)))
      throw Error("Missing terrain or obstacles");
    [data.terrain,data.features]=layers;
    status.hidden=true;
    status.textContent=original;
    return data;
  }catch(error){
    // The editor cannot start with an apparently empty map after an
    // integrity failure. Leave an actionable message in the same panel.
    status.textContent=typeof DecompressionStream==="undefined"?
      "Open this planner in a browser with local decompression support.":
      "The terrain package could not be read. Rebuild the offline planner.";
    throw error;
  }
};
