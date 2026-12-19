/*Removes the fake worker warning and makes rendering smoother*/ 
pdfjsLib.GlobalWorkerOptions.workerSrc = "https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js";
let selectedFiles = [];
let jobListing = null;
let personalCV =null;
let personalJob = null;

            //personal actions 
            const dropZonePersonalCV = document.getElementById("dropZonePersonalCV");
            const dropZonePersonalJob = document.getElementById("dropZonePersonalJob");
            const personalUploadButton = document.getElementById("personalUploadButton");
//Button event handlers and drop boxes
            document.getElementById("rewriteBtn").addEventListener("click", () => {
                if(!personalCV){
                    alert("Please Upload a CV first (PDF)");
                    return;
                }
                sendFile([personalCV], personalJob, "rewrite");
            });
            
            function personalDrop(zone, isCV){
                zone.addEventListener("dragover", (e) => {e.preventDefault();});
                zone.addEventListener("drop", (e)=>{
                    
                    e.preventDefault();
                    
                    const pdfs = Array.from(e.dataTransfer.files).filter(f => f.type === "application/pdf");
                    if (pdfs.length === 0){
                        alert("PDFs Only");
                        return;
                    }
                    if(isCV){
                        if(personalCV){
                            alert("A CV is already loaded - remove this first before trying to upload another.");
                            return;
                        }
                        //personal check, can only upload 1 cv
                        if (pdfs.length > 1){
                            alert("One CV only please");
                            return;
                        }
                        personalCV = pdfs[0];
                        zone.textContent = "CV: " + personalCV.name;
                    }
                    else{
                        personalJob = pdfs[0];
                        zone.textContent = "Job: " + personalJob.name;
                    }
                });
            }
            personalDrop(dropZonePersonalCV, true);
            personalDrop(dropZonePersonalJob, false);
            
            personalUploadButton.addEventListener("click", () => {
                if (!personalCV){
                    alert("Upload a CV first");
                    return;
                }
                sendFile([personalCV], personalJob, "personal");
            })

            //Unhides the views
            const views = document.querySelectorAll(".view");
            function show(id){
                views.forEach(v => v.classList.toggle("hidden", v.id !== id));
                document.getElementById("backButton").classList.toggle("hidden", id === "home" );
            }
            document.querySelectorAll("[data-go]").forEach(btn => {
                btn.addEventListener("click", () => show(btn.dataset.go));
            });
            
            //Exit button (shutting down the server)
            const exitButton = document.getElementById("exit");
            if(exitButton){
                exitButton.addEventListener("click", async () => {
                    if(!confirm("Would you like to close the AI CV Evaluator?")){
                        return;
                    }
                    try{
                        await fetch("/exit", {method: "POST"});
                    }
                    catch(err){
                        //Empty because we dont want an error message to be thrown when app closes 
                    }
                    document.getElementById("shutdownScreen").classList.remove("hidden");
                });
            }
            const dropZoneCV = document.getElementById("dropZoneCV");
            const dropZoneJob = document.getElementById("dropZoneJob");

            function dropZone(zone, isCV){
                zone.addEventListener("dragover", (e) => {e.preventDefault();});
                zone.addEventListener("drop", (e)=>{
                    
                    e.preventDefault();
                    //Safe Guard
                    const pdfs = Array.from(e.dataTransfer.files).filter(f => f.type === "application/pdf");
                    if (pdfs.length ===0){
                        alert("PDFs only please"); 
                        return
                    }
                    
                    if(isCV){
                        selectedFiles = selectedFiles.concat(pdfs);
                        if(selectedFiles.length === 1){
                            zone.textContent = "CV: " + selectedFiles[0].name;
                        }
                        else{
                            zone.textContent = selectedFiles.length + " CVs Uploaded";
                        }
                    }
                    else{
                        jobListing = pdfs[0];
                        zone.textContent = "Job: " + jobListing.name;
                    }

                });
            }
            const uploadButton = document.getElementById("uploadButton");
            uploadButton.addEventListener("click", () =>{

                if(selectedFiles.length === 0){
                    alert("Upload a file first please!");
                    return;
                }
                sendFile(selectedFiles, jobListing, "organisation");
                
            });

            //Used for clearing whats in the dropox personal
            const clearPersonal = document.getElementById("clearPersonal");
            clearPersonal.addEventListener("click", () => {
                //reset 
                personalCV = null;
                personalJob = null;

                //restore original view 
                dropZonePersonalCV.textContent = "Drop your CV here (pdf)";
                dropZonePersonalJob.textContent = "Drop your JobListing here (pdf)";

                //clear prvious results 
                document.getElementById("personalResult").classList.add("hidden");
                document.getElementById("personalPdf").innerHTML = "";
                document.getElementById("rewriteResult").classList.add("hidden");

                //removing teh blocks so they dont just stay there afetrt 
                ["bannerArea", "confidenceArea", "rewriteLinks"].forEach(id => {
                    const el = document.getElementById(id);
                    if (el){
                        el.remove();
                    }
                });
                personalUploadButton.classList.remove("hidden");
            });

            //for org
            const clearOrg = document.getElementById("clearOrg");
            clearOrg.addEventListener("click", () => {
                selectedFiles = [];
                jobListing = null;
                dropZoneCV.textContent = "Drop your CV here (pdf)";
                dropZoneJob.textContent = "Drop your JobListing here (pdf)";
                document.getElementById("leaderboard").innerHTML = "";
                document.getElementById("pdf").innerHTML = "";
            })
            //Helpers for leaderbboard
            //Leader board inspired by https://codepen.io
            
            //Turns line into objects
            function parseRanking(text){
                return text.trim().split("\n").map(line => {
                    const m = line.match(/^\s*(\d+)\.\s*(.+?)\s*-\s*([\d.]+)\/10/);
                    return m ? {
                        rank: m[1], name: m[2], score: m[3]
                    } : null;
                }).filter(Boolean);
            }
//Rendering
            //render the styled leaderboard
            function renderLeaderboard(items){
                const board = document.getElementById("leaderboard");
                board.innerHTML = "<h2>Ranking</h2>";
                const medal = ["gold", "silver", "bronze"];
                items.forEach((it, i) => {
                    const row = document.createElement("div");
                    row.className = "boardRow";
                    const flagged = (it.warnings || []).some(w => classifyWarning(w).level === "danger");
                    row.innerHTML = `<span class="rank ${medal[i] || ''}">${it.rank}</span>` + `<span class="name"></span>` + `<span class="secCol">${flagged ? "\u26A0" : ""}</span>` + `<span class="score">${it.score}/10</span>` + `<span class="pdfCol"></span>`;
                    //removes the hex at start of name when printing leaderboard
                    row.querySelector(".name").textContent = it.name.replace(/^[0-9a-f]{8}_/i, "");

                    //Notifies if a flagged cv was evaluated
                    if(flagged){
                        row.querySelector(".secCol").title = "Hidden Text was found and removed";
                    }

                    //annottaetd (red-pen) PDF link, opens in a new tab 
                    if(it.annotated){
                        const a = document.createElement("a");
                        a.href = it.annotated;
                        a.target = "_blank";
                        a.textContent = "View";
                        row.querySelector(".pdfCol").appendChild(a);
                    }
                    board.appendChild(row);
                });
            }
            dropZone(dropZoneCV, true);
            dropZone(dropZoneJob, false);

            function renderGauge(score){
                score = Math.max(0, Math.min(10, Number(score) || 0));
                const percent = (score/10)*100;
                document.getElementById("scoreProgress").style.strokeDashoffset = 100 - percent;
                document.getElementById("scoreBigNumber").textContent = score.toFixed(1);
            }

            //Helper for pathing in sendFile method 
            async function renderPersonal(result){
                const box = document.getElementById("personalResult");
                
                renderBanners(result.warnings);
                renderGauge(result.score);
                document.getElementById("rewriteBtn").classList.toggle("hidden", !result.canRewrite);
                renderConfidence(result);
                box.classList.remove("hidden");

                /*Hides Upload button after evaluation*/
                personalUploadButton.classList.add("hidden");
                if(result.annotated){
                    const notes = await fetch(result.annotated.replace(/\.pdf$/, ".annotations.json")).then(r => r.json()).catch(() => null);
                    render(result.annotated, "personalPdf", notes);
                }
            }
            
            //This function will do the actual displaying of the pdfs
            //async allows us to use the await key words which will pause the function when a step is taking too long to prevent freezing etc
            async function render(source, targetId = "pdf", annotations=null) {
                
                const pagesOb = document.getElementById(targetId);
                //this prevents the piling up of pages if a user were to drop a second cv in the box
                pagesOb.innerHTML="";
                
                const docSrc = (typeof source === "string") ? {url: source} : {data: await source.arrayBuffer()};
                const pdf = await pdfjsLib.getDocument(docSrc).promise;

                //Runs once per page
                for(let n = 1; n <= pdf.numPages; n++){
                    const page = await pdf.getPage(n);

                    const DPR = window.devicePixelRatio || 1;
                    const scale = DPR*1.5;
                    //controls the scale of the page
                    const view = page.getViewport({scale: 1.5*DPR});
                    const pageW = page.getViewport({scale: 1}).width;

                    //This block is just for the creation of the canvas objects 
                    const canvas = document.createElement("canvas");
                    canvas.width = view.width;
                    canvas.height = view.height;

                    await page.render({canvasContext: canvas.getContext("2d"), viewport: view}).promise;
                    const canvasV2 = trimEmptySpace(canvas);
                    canvasV2.style.width = "100%";
                    canvasV2.style.display = "block";
                    const wrap = document.createElement("div");
                    wrap.className = "pageWrap";
                    wrap.appendChild(canvasV2);
                    
                    //overlay a marker for every highlight 
                    if(annotations){
                        const visHpoints = canvasV2.height / scale;
                        annotations.filter(a => a.page === n - 1).forEach(a => {
                            a.rects.forEach(r => {
                                const [x0, top, x1, bottom] = r;
                                const marker = document.createElement("div");
                                
                                marker.className = "annotMarker";
                                marker.classList.add("score" + a.score);
                                marker.style.left = (x0 / pageW * 100) + "%";
                                marker.style.width = ((x1 - x0) / pageW *100) + "%";
                                marker.style.top = (top/visHpoints * 100) + "%";
                                marker.style.height = ((bottom - top) / visHpoints * 100) + "%";

                                const note = a.notes.join("\n\n");

                                marker.addEventListener("mouseenter", (e) => showTip(note, e));
                                marker.addEventListener("mousemove", (e) => moveTip(e));
                                marker.addEventListener("mouseleave", hideTip);

                                wrap.appendChild(marker);
                            });
                        });
                    }
                    pagesOb.appendChild(wrap);
                }
                
            }
            //helpers for the render method
            function showTip(text, e){
                const tip = document.getElementById("annotTip");
                tip.textContent = text;
                tip.classList.remove("hidden");
                moveTip(e);
            }
            function moveTip(e){
                const tip = document.getElementById("annotTip");
                tip.style.left = (e.clientX + 14) + "px";
                tip.style.top = (e.clientY + 14) + "px";
            }
            function hideTip(){
                document.getElementById("annotTip").classList.add("hidden");
            }

            
            function renderRewrite(data){
                // \u2192 is a Unicode escape for the arrow character. its hex for →
                document.getElementById("scoreDelta").textContent = `Score: ${data.initialScore}/10 \u2192 ${data.finalScore}/10`;

                //Builds a little section showing what was changed in the rewrite 
                const list = document.getElementById("changesList");
                list.innerHTML="";
                (data.changes || []).forEach(c => {
                    const li = document.createElement("li");
                    li.textContent = `[${c.criterion}] ${c.description}`;
                    list.appendChild(li);
                });

                render(personalCV, "original");
                if(data.rewrittenPDF){
                    render(data.rewrittenPDF, "new");
                }
                //download links for rewritten pdf, md, and greenredpen pdfs
                const box = document.getElementById("rewriteResult");
                const old = document.getElementById("rewriteLinks");
                if(old){
                    old.remove();
                }
                const links = document.createElement("div");
                links.id = "rewriteLinks";
                const add = (href, label) => {
                    if (!href){
                        return;
                    }
                    const a = document.createElement("a");
                    a.href = href;
                    a.target = "_blank";
                    a.textContent = label;
                    a.className = "rewriteLink";
                    links.appendChild(a);
                };

                //the md sits next to rewritten pdf with same name 
                const mdURL = data.rewrittenPDF ? data.rewrittenPDF.replace(/\.pdf$/, ".md") : null;
                add(data.rewrittenPDF, "Rewritten PDF");
                add(mdURL, "Markdown (.md)");
                add(data.diagnosedPDF, "Diagnosed (red pen)");
                add(data.verifiedPDF, "Verified (green pen)");
                box.appendChild(links);

            }
//Formatting 
            //Many of the pages have empty space, this prevents that empty space from messing up the look of the UI
            function trimEmptySpace(canvas){
                //this context method gives us the methods for reading and writing pixels
                const context = canvas.getContext("2d");
                const {width, height} = canvas;
                //This grabs a snapshot of every pixel on the canvas
                const pix = context.getImageData(0,0,width, height).data;

                let lastRow=0;
                //need to skip the footer/page number 
                const foot = Math.round(height*0.07);
                const start = height - 1 - foot;

                //loops over rows from the bottom to find the empty space fastest
                for(let y = start; y >=0; y--){
                    //this value stays false until we find a coloured pixel
                    let hasContent = false;
                    //inner loop to examine pixels in the row
                    for(let x = 0; x < width; x++){
                        //converts the psoition into a spot in the list
                        //counts how many come before the one we are currently on
                        const j = (y*width+x)*4;
                        const r = pix[j], g =pix[j+1], b = pix[j+2], c=pix[j+3];

                        //This is the part where we are checking whether the pixel is actual content that shouldnt be trimmed 
                        if(c!==0 && (r<250 || g < 250 || b<250)){
                            hasContent=true;
                            break;
                        }
                    }
                    if (hasContent == true){
                        lastRow = y;
                        break;
                    }
                }
                //Adds some space so it doesnt look like we lost info
                const padding = 24;
                const nHeight = Math.min(height, lastRow + padding);

                const trim = document.createElement("canvas");
                trim.width = width;
                trim.height =nHeight;
                trim.getContext("2d").drawImage(canvas, 0,0);
                return trim;
            }
            //Visual loading indicator
            function loading(targetId, message){
                document.getElementById(targetId).innerHTML = `<div class="spinner"></div><p class="loadingMessage">${message}</p>`;
            }

//Sending Files
            async function sendFile(cvFiles, jobF, mode){
                //FormData() allows for us to send both  files as a multipart form data request body
                const form = new FormData();
                cvFiles.forEach(cv => form.append("cv", cv, cv.name));
                if (jobF) form.append("job", jobF, jobF.name);
                let path;
                
                if (mode === "personal"){
                    path = "/evaluate";
                    const box = document.getElementById("personalResult");
                    renderGauge(0);
                    document.getElementById("scoreBigNumber").textContent = "...";
                    box.classList.remove("hidden");
                    loading("personalPdf", "Evaluating...");
                }
                else if(mode === "rewrite"){
                    path = "/rewrite";
                    document.getElementById("personalPdf").innerHTML = "";
                    document.getElementById("rewriteResult").classList.remove("hidden");
                    document.getElementById("scoreDelta").textContent = "Rewriting... This may take a few minutes";
                    document.getElementById("changesList").innerHTML = "";
                    document.getElementById("original").innerHTML = "";
                    document.getElementById("new").innerHTML = "";
                    loading("new", "Rewriting...")
                }
                else{
                    path = "/rank"
                    loading("leaderboard", "Scoring...");
                }
                
                //Server down
                let response;
                try{
                    response = await fetch(path, {method: "POST", body: form});
                }
                catch (err){
                    showError(mode, "Cant reach server");
                    return;
                }

                //Server answered with an error code
                if(!response.ok){
                    let msg = response.status ===413 ? "This CV is too large (max 60MB)." : `Error ${response.status}`;
                    try {
                        const body = await response.json();
                        if (body && body.error){
                            msg = body.error;
                        }
                    }
                    catch (_) {
                        
                    }
                    showError(mode, msg);
                    return;
                }
                //successful cnnection but malformed body
                try{
                    if(mode ==="personal"){
                        const result = await response.json();
                        await renderPersonal(result);
                    }
                    else if(mode === "rewrite"){
                        const load = await response.json();
                        renderRewrite(load.rewrite);
                    }
                    else{
                        const items = await response.json();
                        renderLeaderboard(items);
                    }
                }
                catch(err){
                    showError(mode, "Got a bad response from server");
                }

            }
//Helper for error handling 
            //{uts a plain text message into a target box. Preventing a server error string from injecting markup
            function setMessage(targetId, text){
                const box = document.getElementById(targetId);
                box.innerHTML = "";
                const p = document.createElement("p");
                p.className = "loadingMessage";
                p.textContent = text;
                box.appendChild(p);
            }

            //Shows an erro in the right place for whichever mode failed 
            function showError(mode, msg){
                if (mode === "personal"){
                    document.getElementById("scoreBigNumber").textContent = "!";
                    setMessage("personalPdf", msg);
                    //Allow user to retry
                    personalUploadButton.classList.remove("hidden");
                }
                else if (mode === "rewrite"){
                    //A rewrite failure mainly due to model output limit 
                    const friendly = /max[_ ]?tokens|token|limit|truncat/i.test(msg) ? "Rewrite unavailable: Reached token limit" : "Rewrite unavailable: " + msg;
                    document.getElementById("scoreDelta").textContent = friendly;
                    document.getElementById("new").innerHTML = "";
                }
                else{
                    setMessage("leaderboard", msg);
                }
            }
//Helpers for warnings 
            //Classifies the pipeline warning into a severity + candidate message
            function classifyWarning(w){
                const t = w.toLowerCase();
                //Magenta warning for hidden/injected/conceeled text
                if(t.includes("concealed") || t.includes("prompt injection") || t.includes("invisible characters")){
                    return {level: "danger", text: "This cv has hidden text that was removed before evaluation"};
                }
                //Non-english cvs 
                if (t.includes("cjk")){
                    return{level: "warn", text: "This looks like a non-english CV - The score us hence unreliable"};
                }
                //text has been pushed outside of the printable page 
                if(t.includes("layout overflow") || t.includes("outside of page")){
                    return{level: "warn", text: "Part of your CV is outside the page and cant be read "};
                }
                //font doesnt have a unicod map
                if(t.includes("unmappable") || t.includes("[unreadable]")){
                    return{level: "warn", text: "Some text cant be read due to strange font"};
                }
                //scanned/image only page 
                if(t.includes("scanned") || t.includes("no extractable text")){
                    return{level: "warn", text: "Part of your CV seems to be a scanned image and cant be read"}
                }
                return{level:"note", text: w};

            }
            //Building a banner for user to see
            function renderBanners(warnings){ 
                const box = document.getElementById("personalResult");
                const old = document.getElementById("bannerArea");
                
                if(old){
                    old.remove();
                }

                const area = document.createElement("div");
                area.id = "bannerArea";

                const notes = [];
                (warnings || []).forEach(w => {
                    const c = classifyWarning(w);
                    if (c.level === "note"){
                        notes.push(c.text);
                        return;
                    }
                    const b = document.createElement("div");
                    b.className = "banner " + c.level;
                    //"\u26A0 " is the unicode escape for ⚠
                    b.textContent = (c.level === "danger" ? "\u26A0 " : "") + c.text;
                    area.appendChild(b);
                });

                //colapse low-priority notes into details 
                if(notes.length){
                    const det = document.createElement("details");
                    det.className = "processingNotes";
                    const sum = document.createElement("summary");
                    sum.textContent = `Processing Notes (${notes.length})`;
                    det.appendChild(sum);
                    notes.forEach(n => {
                        const p = document.createElement("p");
                        p.textContent = n;
                        det.appendChild(p);
                    });
                    area.appendChild(det);
                }
                const pdfBox = document.getElementById("personalPdf");
                pdfBox.parentNode.insertBefore(area, pdfBox);
            }
            //Showing where the members agree the most: confidence + dispersion 
            function renderConfidence(result){
                const box = document.getElementById("personalResult");
                const old = document.getElementById("confidenceArea");
                if(old){
                    old.remove();
                }
                if(!result.confidence){
                    return;
                }

                const area = document.createElement("div");
                area.id = "confidenceArea";
                area.className = "confidence " + result.confidence;

                const label = document.createElement("p");
                label.className = "confLabel";
                label.textContent = `Confidence: ${result.confidence}` + (result.dispersion != null ? ` (spread ${result.dispersion.toFixed(2)})` : "");
                area.appendChild(label);

                //Occurs when judges disagree or some abstain 
                if(result.confidence === "low"){
                    const note = document.createElement("p");
                    note.className = "confNote";
                    note.textContent = "Judges disagreed or some abstained";
                    area.appendChild(note);
                }

                //top criteria where members disagreed
                const cd = result.criterionDispersion ||{};
                const top = Object.entries(cd).filter(([,v]) => v > 0).sort((a, b) => b[1] - a[1]).slice(0,3);
                if(top.length){
                    const p = document.createElement("p");
                    p.className = "disagree";
                    p.textContent = "Members disagreed most on: " + top.map(([k, v]) => `${k} (${v.toFixed(2)})`).join(", ");
                    area.appendChild(p);
                }
                box.appendChild(area);
            }


           