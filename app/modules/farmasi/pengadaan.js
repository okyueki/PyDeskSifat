const $=id=>document.getElementById(id), el=$('bodyplan'), modal=$('drawer');
const esc=s=>String(s??'—').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;');
const num=n=>n==null?'—':Number(n).toLocaleString('id-ID',{maximumFractionDigits:2});
const rp=n=>n==null?'Harga belum tersedia':'Rp '+num(n);
const option=(v,label,sel)=>'<option value="'+esc(v)+'" '+(v===sel?'selected':'')+'>'+esc(label)+'</option>';
const panel=(title,body)=>{$('caption').textContent=title;el.innerHTML=body;if(!modal.open)modal.showModal()};
$('closepanel').onclick=()=>modal.close();
async function post(path,payload){
 const res=await fetch('/farmasi/'+path,{method:'POST',headers:{'Content-Type':'application/json','X-Farmasi':'1'},body:JSON.stringify(payload)});
 if(res.redirected)throw Error('Sesi berakhir. Masuk kembali.');
 if(res.headers.get('content-type')?.includes('text/csv')){
  const url=URL.createObjectURL(await res.blob()), a=document.createElement('a');
  a.href=url;a.download='Draft-PO.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),5000);return;
 }
 const d=await res.json();
 if(!res.ok)throw Error(typeof d.detail==='string'?d.detail:'Periksa jumlah dan pilihan');
 return d;
}
async function matchOrder(g){
 const res=await fetch('/farmasi/draft/'+g.id+'/sp',{headers:{'X-Farmasi':'1'}});
 if(res.redirected)throw Error('Sesi berakhir. Masuk kembali.');
 const result=await res.json();
 if(!res.ok)throw Error(result.detail);
 const options=result.options;
 if(!options.length){
  panel('Cocokkan SP','<p>Belum ada SP yang cocok dengan obat, pemasok, tanggal draft dan sisa jumlah. Periksa kembali setelah pembaruan data.</p>');
  return;
 }
 panel('Cocokkan SP','<label>Surat pesanan dan obat<select id="orderPick" style="display:block;width:100%">'+
  options.map((o,i)=>option(i,o.sp+' · '+o.nama+' · '+o.pemasok,0)).join('')+
  '</select></label><p class="part" id="orderInfo"></p><label>Jumlah satuan dasar <input id="orderQty" type="number" min="1" step="1"></label>'+
  '<p class="note">Periksa nomor SP dan jumlah sebelum menghubungkan. Tindakan ini hanya mencatat kecocokan di dashboard.</p>'+
  '<button class="primary" id="orderSave">Hubungkan SP</button><small role="alert" id="orderError"></small>');
 const current=()=>options[Number($('orderPick').value)];
 const update=()=>{
  const o=current();
  $('orderInfo').textContent=o.tanggal+' · Sisa draft '+num(o.sisa_draft)+' · Belum tertaut pada SP '+num(o.sisa_sp);
  $('orderQty').value=$('orderQty').max=o.maksimal;
 };
 $('orderPick').onchange=update;update();
 $('orderSave').onclick=async()=>{
  const {sp,obat,vendor}=current(),jumlah=Number($('orderQty').value);
  if(!$('orderQty').reportValidity()||!jumlah)return;
  $('orderSave').disabled=true;
  try{
   await post('draft/'+g.id+'/cocokkan',{sp,obat,vendor,jumlah,versi:g.versi,sumber:result.version});
   location.reload();
  }catch(err){$('orderError').textContent=err.message;$('orderSave').disabled=false}
 };
}
function breakdown(d){
 return Object.entries(d.totals).map(([v,t])=>{
 const lines=d.lines.filter(l=>l.vendor===v),extra=d.basket.biaya?.[v];
 return '<div class="part"><div class="rowx"><b>'+esc(lines[0].pemasok)+'</b><b class="push">'+rp(t)+'</b></div>'+
 lines.map(l=>'<div class="rowx">'+esc(l.nama)+' · '+num(l.qty)+' '+esc(l.unit)+' × '+num(l.faktor)+' × '+rp(l.harga)+'<span class="push">'+rp(l.nilai)+'</span></div>').join('')+
 (extra?.pajak?'<small>Pajak tambahan · '+rp(extra.pajak)+'</small>':'')+
 (extra?.meterai?'<small>Meterai · '+rp(extra.meterai)+'</small>':'')+'</div>'
 }).join('')+'<p class="mt-2"><b>Estimasi '+(d.lines.some(l=>l.nilai==null)?'sementara · ':'')+rp(d.total)+'</b></p>'+
 [...d.errors,...d.holds].map(x=>'<small>'+esc(x)+'</small>').join('');
}
if(!data){
 $('history').innerHTML=groups.map((g,i)=>{
 const btn=(a,label,v='')=>'<button data-action="'+a+'" data-idx="'+i+'" data-v="'+esc(v)+'">'+esc(label)+'</button>';
 const exported=['Diekspor','Terhubung sebagian'].includes(g.status), frozen=['Ditinjau','Diekspor'].includes(g.status);
 return '<article class="box"><div class="rowx"><b>'+esc(g.status)+' · '+esc(g.id.slice(0,8))+'</b><small>'+esc(g.waktu)+' · '+esc(g.pembuat)+' · v'+g.versi+'</small></div>'+breakdown(g)+
 g.links.map(t=>'<small>SP '+esc(t.sp)+' · '+esc(t.id)+' · '+num(t.qty)+' satuan dasar</small>').join('')+
 '<div class="rowx">'+(g.status==='Draft'?btn('ubah','Ubah')+(g.holds.length?'':btn('tinjau','Tinjau')):'')+
 (frozen?btn('revisi','Revisi')+btn('ekspor','CSV rekap')+Object.keys(g.totals).map(v=>btn('ekspor','CSV '+v,v)).join(''):'')+
 (exported?btn('cocokkan','Cocokkan SP'):'')+
 (!['Batal','Terhubung penuh'].includes(g.status)?btn('batal','Batalkan sisa'):'')+'</div></article>'
 }).join('')||'<div class="box"><h2>Belum ada Draft PO</h2>Pilih obat di Perencanaan kebutuhan untuk meninjau anggaran.</div>';
 $('history').onclick=async e=>{
 const {action,idx,v}=e.target.dataset;if(!action)return;
 const g=groups[idx],payload={versi:g.versi,vendor:v};
 if(['ubah','revisi'].includes(action)){
  location.href='?tab=perencanaan&depo='+encodeURIComponent(g.scope.join(','))+'&kanal='+g.basket.channel+'&edit='+g.id;return;
 }
 if(action==='batal'){payload.alasan=prompt('Alasan pembatalan sisa draft');if(!payload.alasan)return}
 if(action==='tinjau'&&!confirm('Konfirmasi jumlah, pembulatan dan biaya untuk membekukan draft?'))return;
 if(action==='cocokkan'){
  try{await matchOrder(g)}catch(err){alert(err.message)}
  return;
 }
 try{await post('draft/'+g.id+'/'+action,payload);location.reload()}catch(err){alert(err.message)}
 };
 return;
}
if(!data.rows.length)return;
const rows=data.rows, labels=['Risiko habis','Perlu verifikasi','Perlu pesan','Aman','Tanpa pemakaian'],colors=['#bd394a','#aa6209','#385ac1','#087e75','#778799'];
const edit=groups.find(g=>g.id===new URLSearchParams(location.search).get('edit'));
const extras=new Map(Object.entries(edit?.basket.biaya||{}));
const vendors=()=>[...new Set(lines.map(l=>l.vendor))];
let page=0,lines=edit?.basket.lines||[],reason='',version=0;
const key=Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-'), find=k=>rows.find(r=>r.id===k);
const bars=values=>'<div class="bars">'+values.map((v,i)=>'<span tabindex="0" aria-label="'+data.dates[i]+' · '+num(v)+'" title="'+data.dates[i]+' · '+num(v)+'" style="height:'+(100*v/Math.max(1,...values))+'%"><i>'+data.dates[i].slice(-2)+'</i></span>').join('')+'</div>';
function projection(r){
 const h=r.hitung;
 if(!h.horizon)return '';
 const v=r.pemasok.find(x=>x.id===r.acuan);
 const points=new Set([1,Math.max(1,v.lead),...h.jadwal.map(p=>p[0]),h.horizon]);
 if(h.hari_habis)points.add(h.hari_habis);
 return '<div class="part"><b>Proyeksi saldo · '+h.horizon+' hari</b><table><thead><tr><th>Hari</th><th>Tanpa usulan</th><th>Dengan usulan</th></tr></thead><tbody>'+
 Array.from(points).sort((a,b)=>a-b).map(t=>{
 const s=r.stok+h.jadwal.reduce((a,[day,q])=>a+(day<=t?q:0),0)-t*r.rata;
 return '<tr><td>'+t+'</td><td>'+num(s)+'</td><td>'+num(s+(t>=v.lead?h.jumlah_aktual:0))+'</td></tr>'
 }).join('')+'</tbody></table><small>Posisi saat ini termasuk PO terkonfirmasi hingga hari ke-'+h.horizon+'.</small></div>';
}
function draw(){
 const q=$('input-cari').value.toLowerCase(),f=$('filter').value;
 const match=rows.filter(r=>(r.nama+' '+r.id).toLowerCase().includes(q)&&(!f||(f==='need'?r.hitung.usulan_dasar>0:r.prioritas===Number(f))));
 const counts=labels.map((_,i)=>match.filter(r=>r.prioritas===i).length);
 $('stats').innerHTML=[['Risiko habis',counts[0],colors[0]],['Ada usulan',match.filter(r=>r.hitung.usulan_dasar>0).length,colors[2]],['Perlu verifikasi',counts[1],colors[1]],['Estimasi pilihan','—',colors[3]]].map(([label,n,c],i)=>'<div class="box" style="--tone:'+c+'">'+label+'<b style="color:'+c+'" id="metric'+i+'">'+(i===3?n:num(n))+'</b></div>').join('');
 const trend=data.dates.map((_,i)=>match.filter(r=>r.tren[i]>0).length);
 $('trend').innerHTML=bars(trend);
 $('subtitle').textContent='Jumlah jenis obat yang keluar per hari · '+data.dates[0]+' — '+data.dates.at(-1);
 let pct=0;
 const stops=counts.map((n,i)=>colors[i]+' '+pct+'% '+(pct+=100*n/Math.max(1,match.length))+'%');
 $('distribution').innerHTML='<div class="ring" style="background:conic-gradient('+(match.length?stops.join(','):'#eef2f6,#eef2f6')+')"><b>'+num(match.length)+'</b></div><div style="flex:1">'+labels.map((l,i)=>'<div class="rowx"><span><i class="line" style="background:'+colors[i]+'"></i>'+l+'</span><b class="push">'+num(counts[i])+'</b></div>').join('')+'</div>';
 $('count').textContent=num(match.length)+' obat';
 $('list').innerHTML=match.slice(page*25,page*25+25).map(r=>{
 const h=r.hitung,p=r.prioritas;
 return '<tr><td><input type="checkbox" aria-label="Pilih '+esc(r.nama)+'" data-pick="'+esc(r.id)+'" '+(lines.some(l=>l.id===r.id)?'checked ':'')+(!h.usulan_dasar||r.alasan.length?'disabled':'')+'></td>'+
 '<td><button class="name" data-detail="'+esc(r.id)+'">'+esc(r.nama)+'</button><small>'+esc(r.id)+' · '+esc(r.satuan[r.unit].label)+'</small></td>'+
 [r.stok,r.rata,h.rop,h.po_aktif].map(n=>'<td>'+num(n)+'</td>').join('')+'<td><b>'+num(h.jumlah_kemasan)+'</b> '+(h.jumlah_kemasan?esc(r.satuan[r.beli].label):'')+'</td><td><span class="badgep" style="color:'+colors[p]+';background:'+colors[p]+'12">'+labels[p]+'</span></td></tr>'
 }).join('')||'<tr><td colspan="8">Tidak ada obat yang cocok.</td></tr>';
 $('prev').disabled=page===0;$('next').disabled=(page+1)*25>=match.length;$('pages').textContent='Halaman '+(page+1)+' dari '+Math.max(1,Math.ceil(match.length/25));
 dock();
}
function dock(){
 $('dock').hidden=!lines.length;
 $('selected').textContent=new Set(lines.map(l=>l.id)).size+' obat dipilih';
 let missing=false,total=0;
 for(const l of lines){
 const r=find(l.id),p=r?.pemasok.find(x=>x.id===l.vendor)?.harga,f=r?.satuan[l.unit]?.faktor;
 if(!p||!f)missing=true;else total+=Math.round(l.qty*f*p);
 }
 for(const v of vendors()){
  const cost=extras.get(v);if(cost)total+=cost.pajak+cost.meterai;
 }
 $('sum').textContent=$('metric3').textContent=lines.length?rp(total)+(missing?' *':''):'—';
}
$('list').onchange=e=>{
 const r=find(e.target.dataset.pick);if(!r)return;
 if(e.target.checked)lines.push({id:r.id,vendor:r.acuan,acuan:r.acuan,unit:r.beli,qty:r.hitung.jumlah_kemasan});
 else lines=lines.filter(l=>l.id!==r.id);
 dock();
};
function allocate(r,o){
 if(lines.length&&!confirm('Menyimpan alokasi akan memuat ulang perencanaan dan menghapus pilihan sementara. Lanjutkan?'))return;
 const choices=data.tujuan;
 const entries=o.alokasi.length?o.alokasi.map(a=>({depo:a.depo,qty:Number(a.qty),eta:a.eta})):
  [{depo:'',qty:o.sisa,eta:''}];
 panel('Tujuan dan tanggal tiba','<b>'+esc(r.nama)+'</b><p>SP '+esc(o.sp)+' · Sisa '+num(o.sisa)+' '+esc(r.satuan[r.unit].label)+'</p>'+
  '<div id="destRows"></div><button id="addDest">+ Depo</button><p id="rest"></p>'+
  '<label>Sumber konfirmasi<input id="evidence" maxlength="300" placeholder="Referensi dari pemasok" class="w-100"></label>'+
  '<p class="note">Alokasi ini menggantikan seluruh pembagian untuk obat pada SP ini. Perubahan hanya tersimpan di dashboard.</p>'+
  '<button class="primary" id="saveDest">Simpan alokasi</button><small id="destMsg" role="alert"></small>');
 function update(){
  const rest=o.sisa-entries.reduce((t,l)=>t+l.qty,0);
  $('rest').textContent='Belum dialokasikan · '+num(rest);
  $('saveDest').disabled=rest!==0||!$('evidence').value.trim()||entries.some(x=>!choices.includes(x.depo)||!Number.isInteger(x.qty)||x.qty<=0||!x.eta)||new Set(entries.map(x=>x.depo)).size!==entries.length;
 }
 function render(){
  $('destRows').innerHTML=entries.map((x,i)=>'<div class="rowx part">'+
  '<label>Depo<select data-prop="depo" data-row="'+i+'">'+option('','Pilih lokasi',x.depo)+choices.map(d=>option(d,data.locations[d],x.depo)).join('')+'</select></label>'+
  '<label>Jumlah<input type="number" min="1" step="1" data-row="'+i+'" data-prop="qty" value="'+x.qty+'"></label>'+
  '<label>Tiba<input type="date" data-row="'+i+'" data-prop="eta" value="'+esc(x.eta)+'"></label>'+
  (entries.length>1?'<button data-del="'+i+'">Hapus</button>':'')+'</div>').join('');
  $('addDest').disabled=entries.length>=choices.length;update();
 }
 $('destRows').oninput=e=>{
  const n=e.target,k=n.dataset.prop;
  if(k)entries[+n.dataset.row][k]=k==='qty'?Number(n.value):n.value;
  update();
 };
 $('destRows').onclick=e=>{if(e.target.dataset.del!==undefined){entries.splice(+e.target.dataset.del,1);render()}};
 $('evidence').oninput=update;
 $('addDest').onclick=()=>{entries.push({depo:'',qty:0,eta:''});render()};
 $('saveDest').onclick=async()=>{
  $('saveDest').disabled=true;
  try{
   await post('perencanaan/alokasi',{version:data.version,sp:o.sp,obat:r.id,bukti:$('evidence').value.trim(),lokasi:entries});
   location.reload();
  }catch(err){$('destMsg').textContent=err.message;update()}
 };
 render();
}
$('list').onclick=e=>{
 const r=find(e.target.dataset.detail);if(!r)return;
 const h=r.hitung;
 panel(r.nama,'<small>'+esc(r.id)+' · '+esc(r.satuan[r.unit].label)+'</small>'+
 [...r.alasan,...(h.peringatan||[])].map(x=>'<div class="note">'+esc(x)+'</div>').join('')+
 '<div class="part"><b>Stok '+num(r.stok)+'</b> · Penjualan hari ini '+num(r.jual)+data.scope.map(d=>'<div>'+esc(data.locations[d])+' · '+num(r.saldo[d])+'</div>').join('')+'</div>'+
 '<div class="part">Pemakaian 14 hari · '+num(r.rata)+' per hari'+bars(r.tren)+'<small>'+r.tren.map(num).join(' · ')+'</small></div>'+
 '<div class="part">Minimum master '+num(r.minimum)+' · Minimum usulan '+num(h.min_usulan)+' · ROP '+num(h.rop)+' · Target '+num(h.threshold)+'<br>Posisi stok '+num(h.posisi_stok)+' · Usulan dasar '+num(h.usulan_dasar)+'</div>'+
 projection(r)+'<div class="part"><b>PO berjalan dan selisih</b>'+ (r.po.map((o,i)=>'<div>'+esc(o.sp)+' · '+esc(o.vendor)+' · Sisa '+num(o.sisa)+' · '+(o.periksa?'Perlu konfirmasi':o.alokasi.map(a=>esc(a.eta)+' × '+num(a.qty)+' · '+esc(data.locations[a.depo])).join(', '))+
 (data.can_allocate&&data.tujuan.length&&o.status==='Proses Pesan'&&!o.invalid&&o.sisa>0?' <button data-allocate="'+i+'">Atur alokasi</button>':'')+'</div>').join('')||'<small>Tidak ada sisa tercatat</small>')+'</div>'+
 '<div class="part"><b>Estimasi netto pembelian terakhir per satuan dasar</b>'+r.pemasok.map(v=>'<p>'+esc(v.nama)+(v.id===r.acuan?' · Acuan':'')+' · '+rp(v.harga)+'<small>'+esc(v.asal)+' '+esc(v.faktur)+' · '+esc(v.tgl)+' · '+num(v.lead)+' hari · '+v.sampel+' sampel '+(v.estimasi?'pemasok':'obat')+'</small></p>').join('')+'</div>');
 el.querySelectorAll('[data-allocate]').forEach(btn=>btn.onclick=()=>allocate(r,r.po[+btn.dataset.allocate]));
};
function feePanel(){
 const boxes=vendors().map((v,i)=>{
  const line=lines.find(l=>l.vendor===v),supplier=find(line.id)?.pemasok.find(p=>p.id===v);
  const fee=extras.get(v)||{pajak:0,meterai:0};
  return '<fieldset class="part"><legend style="font-size:14px">'+esc(supplier?.nama||v)+'</legend><div class="rowx">'+
  ['pajak','meterai'].map(k=>'<label>'+(k==='pajak'?'Pajak tambahan':'Meterai')+' (Rp) <input type="number" min="0" step="1" data-fee="'+k+'" data-owner="'+i+'" value="'+fee[k]+'"></label>').join('')+
  '</div><label><input type="checkbox" data-fee="konfirmasi" data-owner="'+i+'" '+(fee.konfirmasi?'checked':'')+'> Biaya ini belum masuk harga beli</label></fieldset>';
 });
 return '<details class="part" '+(vendors().some(v=>extras.has(v))?'open':'')+'><summary>Biaya tambahan per pemasok</summary>'+boxes.join('')+'</details>';
}
function payload(){
 const biaya=Object.fromEntries(vendors().filter(v=>extras.has(v)).map(v=>[v,extras.get(v)]));
 return {biaya,version:data.version,scope:data.scope,channel:data.channel,key,lines,alasan:reason}}
async function refresh(){
 const n=++version;
 $('savepo').disabled=true;
 try{
 const d=await post('perencanaan/pratinjau',payload());if(n!==version||!$('review'))return;
 $('review').innerHTML=breakdown(d)+[...new Set(lines.map(l=>l.id))].map(k=>{
 const a=d.lines.filter(l=>l.id===k),qty=a.reduce((s,l)=>s+Number(l.dasar),0),need=a[0].hitung.usulan_dasar;
 return '<small>'+esc(a[0].nama)+' · Kebutuhan '+num(need)+' · Alokasi '+num(qty)+' · Selisih '+num(qty-need)+'</small>';
 }).join('');
 $('savepo').disabled=!!d.errors.length||!!(edit&&!reason);
 }catch(err){if(n===version&&$('review'))$('review').textContent=err.message}
}
function basket(){
 panel('Alokasi & anggaran',lines.map((l,i)=>{
 const r=find(l.id);if(!r)return '<div>Obat tidak lagi aktif</div>';
 const vendor=(v)=>r.pemasok.map(x=>option(x.id,x.nama+' · '+num(x.lead)+' hari',v)).join('');
 return '<div class="part"><b>'+esc(r.nama)+'</b>'+
 (lines.findIndex(x=>x.id===l.id)===i?'<label class="rowx">Acuan waktu tunggu <select data-i="'+i+'" data-field="acuan">'+vendor(l.acuan)+'</select></label>':'')+
 '<div class="rowx mt-2"><select aria-label="Pemasok" data-i="'+i+'" data-field="vendor">'+vendor(l.vendor)+'</select>'+
 '<input type="number" min="1" aria-label="Jumlah kemasan" data-i="'+i+'" data-field="qty" value="'+l.qty+'">'+
 '<select aria-label="Satuan beli" data-i="'+i+'" data-field="unit">'+Object.entries(r.satuan).map(([u,s])=>option(u,s.label+' × '+num(s.faktor),l.unit)).join('')+'</select>'+
 '<button data-remove="'+i+'">Hapus</button>'+(r.pemasok.length>1?'<button data-more="'+i+'">+ Pemasok</button>':'')+'</div></div>'
 }).join('')+'<div id="fees">'+feePanel()+'</div><input class="mt-2 w-100" id="reason" placeholder="Alasan perubahan atau selisih kemasan" value="'+esc(reason)+'"><div id="review" aria-live="polite"></div><button id="savepo" class="primary mt-2" disabled>'+(edit?'Simpan revisi':'Buat draft')+'</button>');
 $('fees').oninput=e=>{
 const n=e.target,v=vendors()[+n.dataset.owner],field=n.dataset.fee;
 if(!field)return;
 const fee=extras.get(v)||{pajak:0,meterai:0,konfirmasi:false};
 if(field==='konfirmasi')fee.konfirmasi=n.checked;
 else{
  fee[field]=Number(n.value);
  fee.konfirmasi=false;
  n.closest('fieldset').querySelector('input[type=checkbox]').checked=false;
 }
 extras.set(v,fee);dock();refresh();
 };
 $('reason').oninput=e=>{reason=e.target.value;refresh()};
 el.querySelectorAll('[data-field]').forEach(node=>node.oninput=()=>{
 const l=lines[+node.dataset.i],field=node.dataset.field;
 if(field==='acuan')lines.filter(x=>x.id===l.id).forEach(x=>x.acuan=node.value);
 else if(field==='unit'){
 const u=find(l.id).satuan;
 l.qty=Math.ceil(l.qty*u[l.unit].faktor/u[node.value].faktor);l.unit=node.value;basket();dock();return;
 }else l[field]=field==='qty'?Number(node.value):node.value;
 if(field==='vendor')$('fees').innerHTML=feePanel();
 dock();refresh();
 });
 el.querySelectorAll('[data-remove]').forEach(n=>n.onclick=()=>{lines.splice(+n.dataset.remove,1);draw();if(lines.length)basket();else modal.close()});
 el.querySelectorAll('[data-more]').forEach(n=>n.onclick=()=>{
 const l=lines[+n.dataset.more],other=find(l.id).pemasok.find(v=>!lines.some(x=>x.id===l.id&&x.vendor===v.id));
 if(other){lines.push({...l,vendor:other.id,qty:1});basket();dock()}
 });
 $('savepo').onclick=async()=>{
 $('savepo').disabled=true;
 try{
 if(edit)await post('draft/'+edit.id+'/'+(edit.status==='Draft'?'ubah':'revisi'),{versi:edit.versi,alasan:reason,basket:payload()});
 else await post('draft',payload());
 location.href='?tab=draft_po';
 }catch(err){alert(err.message);refresh()}
 };
 refresh();
}
$('basket').onclick=basket;
$('channel').value=data.channel;
function go(loc,channel){
 if(lines.length&&!confirm('Kosongkan pilihan untuk mengganti cakupan?')){$('channel').value=data.channel;return}
 location.href='?tab=perencanaan&depo='+encodeURIComponent(loc.join(','))+'&kanal='+channel;
}
$('channel').onchange=e=>go(data.scope,e.target.value);
$('depots').onclick=()=>{
 panel('Lokasi persediaan','<div class="rowx">'+Object.entries(data.groups).map(([g,ids])=>'<button data-loc="'+esc(ids.join(','))+'">'+esc(g)+'</button>').join('')+'</div><div style="columns:2">'+Object.entries(data.locations).sort((a,b)=>a[1].localeCompare(b[1])).map(([k,v])=>'<label style="display:block;padding:6px;break-inside:avoid"><input type="checkbox" value="'+esc(k)+'" '+(data.scope.includes(k)?'checked':'')+'> '+esc(v)+'</label>').join('')+'</div><button class="primary" id="apply">Terapkan</button>');
 el.querySelectorAll('[data-loc]').forEach(n=>n.onclick=()=>el.querySelectorAll('input').forEach(x=>x.checked=n.dataset.loc.split(',').includes(x.value)));
 $('apply').onclick=()=>{const loc=Array.from(el.querySelectorAll('input:checked'),x=>x.value);if(loc.length)go(loc,data.channel)};
};
$('input-cari').oninput=$('filter').onchange=()=>{page=0;draw()};
$('prev').onclick=()=>{page--;draw()};$('next').onclick=()=>{page++;draw()};
draw();
if(edit)basket();
