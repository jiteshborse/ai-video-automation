(() => {
  let STATE = null;
  let SELECTED_CID = null;
  let ACTIVE_MEDIA = "video";
  let REFRESH_EPOCH = 0;
  let IN_FLIGHT_IG = 0;
  const PENDING_IG = new Map();

  const $ = (id) => document.getElementById(id);

  function statusPillClass(label) {
    const l = (label || "").toLowerCase();
    if (l.includes("published") || l.includes("rendered") || l.includes("posted") || l.includes("active")) {
      return "pill pill-green";
    }
    if (l.includes("fail") || l.includes("error") || l.includes("incomplete") || l.includes("pause") || l.includes("reauth") || l.includes("revoked")) {
      return "pill pill-red";
    }
    if (l.includes("scheduled") || l.includes("queued") || l.includes("pending") || l.includes("retry") || l.includes("ready")) {
      return "pill pill-amber";
    }
    return "pill pill-muted";
  }

  function formatIstTime(iso) {
    if (!iso) return "--";
    try {
      return new Date(iso).toLocaleString("en-IN", {
        timeZone: "Asia/Kolkata",
        day: "2-digit",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
      }) + " IST";
    } catch {
      return iso;
    }
  }

  function renderOverview() {
    if (!STATE) return;
    const { kpis, today_pipeline, automation, schedule, stats, now_ist } = STATE;

    $("scheduleSubtitle").textContent = automation.paused
      ? "Manual Mode • Daily Auto-Produce & Auto-YouTube OFF • Click Upload on YouTube when ready"
      : `${schedule.timezone} • Daily ${schedule.produce_time} Produce • ${schedule.publish_time} YouTube`;
    $("istClock").textContent = formatIstTime(now_ist);

    const autoBadge = $("automationBadge");
    autoBadge.textContent = automation.paused ? "MANUAL MODE" : "ACTIVE";
    autoBadge.className = automation.paused ? "pill pill-amber" : "pill pill-green pill-live";

    $("btnPauseResume").textContent = automation.paused ? "Resume daily automation" : "Pause daily automation";

    const bumpIfChanged = (el, nextVal) => {
      const s = String(nextVal);
      if (el.textContent !== s) {
        el.textContent = s;
        el.classList.remove("kpi-bump");
        void el.offsetWidth;
        el.classList.add("kpi-bump");
      }
    };
    bumpIfChanged($("kpiGenerated"), kpis.videos_generated);
    bumpIfChanged($("kpiPublished"), kpis.successfully_published);
    bumpIfChanged($("kpiPending"), kpis.pending_approval);
    bumpIfChanged($("kpiFailed"), kpis.failed_uploads);

    const tv = $("todayVideoPill");
    tv.textContent = today_pipeline.todays_video;
    tv.className = statusPillClass(today_pipeline.todays_video);

    const ty = $("todayYoutubePill");
    ty.textContent = today_pipeline.youtube_upload;
    ty.className = statusPillClass(today_pipeline.youtube_upload);

    const ti = $("todayInstagramPill");
    ti.textContent = today_pipeline.instagram_reel;
    ti.className = statusPillClass(today_pipeline.instagram_reel);

    // Job banner
    const job = automation.active_job || {};
    const banner = $("jobBanner");
    const cinBusy = Boolean(job.running);
    if ($("btnCinPreview")) $("btnCinPreview").disabled = cinBusy;
    if ($("btnCinFinal")) $("btnCinFinal").disabled = cinBusy;
    if (job.running) {
      banner.classList.remove("hidden");
      banner.textContent = `Running ${job.type} job: ${job.message || "please wait..."}`;
      $("btnGenerate").disabled = true;
      $("btnPreview").disabled = true;
      $("btnRenderSelected").disabled = true;
    } else if (job.last_error) {
      banner.classList.remove("hidden");
      banner.textContent = `Last job error (${job.type}): ${job.last_error}`;
      $("btnGenerate").disabled = false;
      $("btnPreview").disabled = false;
      $("btnRenderSelected").disabled = false;
    } else {
      if (!banner.dataset.pinned) {
        banner.classList.add("hidden");
      }
      $("btnGenerate").disabled = false;
      $("btnPreview").disabled = false;
      $("btnRenderSelected").disabled = false;
    }

    // Dynamically populate Reference Channel selector from extracted Style Bibles
    const chSel = $("cinChannelSelect");
    const stylesList = STATE.cinematic_styles || [];
    if (chSel && stylesList.length) {
      const prevVal = chSel.value;
      chSel.innerHTML = stylesList
        .map((s) => `<option value="${s.channel_name}">Style: ${s.channel_name} (${s.character_style})</option>`)
        .join("");
      if (prevVal && stylesList.some((s) => s.channel_name === prevVal)) {
        chSel.value = prevVal;
      }
    }

    // Daily & monthly stats
    $("monthlySummaryLabel").textContent = `Today: ${kpis.generated_today} • This month: ${kpis.generated_this_month} generated / ${kpis.published_this_month} published`;
    const dailyChart = $("dailyChart");
    const daily = stats.daily || [];
    const maxDaily = Math.max(1, ...daily.map((d) => d.generated));
    dailyChart.innerHTML = daily.length
      ? daily
          .map((d) => {
            const genPct = Math.round((d.generated / maxDaily) * 100);
            const pubPct = Math.round((d.published / maxDaily) * 100);
            return `<div class="bar-col" title="${d.date}: ${d.generated} generated, ${d.published} published">
              <div class="bar-stack">
                <div class="bar-fill-gen" style="height:${Math.max(4, genPct - pubPct)}%"></div>
                <div class="bar-fill-pub" style="height:${pubPct}%"></div>
              </div>
              <span class="bar-date">${d.date.slice(5)}</span>
            </div>`;
          })
          .join("")
      : `<span class="muted-small">No daily runs yet</span>`;

    $("monthlyPills").innerHTML = (stats.monthly || [])
      .map((m) => `<span class="pill pill-muted">${m.month}: ${m.generated} gen / ${m.published} pub</span>`)
      .join("");

    const cats = stats.by_category || {};
    const maxCat = Math.max(1, ...Object.values(cats));
    $("categoryBars").innerHTML = Object.entries(cats)
      .map(([name, cnt]) => {
        const w = Math.round((cnt / maxCat) * 100);
        return `<div class="cat-row">
          <div class="cat-head"><span>${name}</span><span>${cnt}</span></div>
          <div class="cat-track"><div class="cat-fill" style="width:${w}%"></div></div>
        </div>`;
      })
      .join("");
  }

  function renderInspector() {
    if (!STATE) return;
    const prods = STATE.productions || [];
    const prod = prods.find((p) => p.concept_id === SELECTED_CID) || prods[0];
    if (!prod) {
      $("inspectorTitle").textContent = "No productions yet";
      return;
    }
    SELECTED_CID = prod.concept_id;

    $("inspectorTitle").textContent = prod.concept_title;
    $("inspectorMeta").textContent = `${prod.concept_id} • ${prod.category} • Created ${formatIstTime(prod.creation_date)}`;
    $("inspectorDuration").textContent = prod.duration_s ? `${prod.duration_s}s` : "-- s";

    $("detProdStatus").textContent = `${prod.production_status} (${prod.publishing_status})`;
    $("detPubTime").textContent = prod.published_at
      ? `Published: ${formatIstTime(prod.published_at)}`
      : prod.scheduled_for
      ? `Scheduled: ${formatIstTime(prod.scheduled_for)}`
      : "--";

    if (prod.youtube_url) {
      $("detYoutubeUrl").innerHTML = `<a href="${prod.youtube_url}" target="_blank" rel="noopener">${prod.youtube_url}</a>`;
    } else {
      $("detYoutubeUrl").textContent = prod.youtube_status === "dry_run_ready" ? "Dry-run ready (not uploaded)" : "Not uploaded yet";
    }
    $("detStyleDur").textContent = `${prod.visual_style} • ${prod.duration_s || "--"}s`;

    const errBox = $("detErrorBox");
    if (prod.last_error) {
      errBox.classList.remove("hidden");
      $("detErrorText").textContent = prod.last_error;
    } else {
      errBox.classList.add("hidden");
    }

    $("detWordCount").textContent = prod.word_count || 0;
    $("detScript").textContent = prod.script || "--";

    $("detSources").innerHTML = (prod.research_sources || [])
      .map((s) => `<li><a href="${s.url}" target="_blank" rel="noopener">${s.title || s.url}</a></li>`)
      .join("") || "<li class='muted-small'>No source links recorded</li>";

    const igPosted = Boolean(prod.instagram_uploaded || prod.instagram_status === "posted_manual");
    $("detIgCaption").textContent = prod.instagram_caption || "--";
    $("btnMarkIg").disabled = false;
    $("btnMarkIg").textContent = igPosted ? "IG Uploaded ✓ (Click to unmark)" : "Mark IG uploaded";

    const btnUpload = $("btnUploadYoutube");
    const isPublished = prod.youtube_status === "published";
    const hasFinalMp4 = Boolean(prod.video_url);
    btnUpload.disabled = isPublished || !hasFinalMp4;
    btnUpload.textContent = isPublished ? "Uploaded on YouTube" : "Upload on YouTube";
    btnUpload.title = isPublished
      ? "Already uploaded to YouTube"
      : hasFinalMp4
      ? `Upload ${prod.concept_id} to YouTube now`
      : "Render full 1080x1920 MP4 first before uploading";

    const btnRenderSel = $("btnRenderSelected");
    btnRenderSel.disabled = Boolean(STATE.automation?.active_job?.running) || prod.production_mode === "cinematic_3d";
    btnRenderSel.title = `Render full 1080x1920 MP4 for ${prod.concept_id}`;

    // Mode B Characters / Scene Manifest / QC block
    const cinBlock = $("cinDetailBlock");
    if (prod.production_mode === "cinematic_3d") {
      cinBlock.classList.remove("hidden");
      const chars = (prod.characters || []).map((c) => `${c.name} (${c.archetype}, ${c.accessory})`).join(", ");
      const sceneLines = (prod.storyboard || [])
        .map((s) => `${s.scene_id} [${s.role}, ${s.duration}s]: ${s.camera?.shot_type || ""}/${s.camera?.movement || ""} -> "${s.narration}"`)
        .join("\n");
      const qc = prod.qc_report || {};
      const qcSummary = qc.video_path
        ? `QC: ${qc.passed ? "PASSED" : "FAILED"} | Issues: ${(qc.issues || []).join("; ") || "None"} | Motion delta: ${qc.max_motion_delta ?? "--"}`
        : `QC: Not run yet (Approved for final: ${prod.approved_for_final ? "Yes" : "No"})`;
      $("cinDetailContent").textContent = `Reference Channel: ${prod.reference_channel || "--"}\nCharacters: ${chars || "--"}\n${qcSummary}\n\n${sceneLines}`;
    } else {
      cinBlock.classList.add("hidden");
    }

    // Media preview
    const vid = $("videoPlayer");
    const img = $("thumbPreview");
    const empty = $("mediaEmpty");
    vid.classList.add("hidden");
    img.classList.add("hidden");
    empty.classList.add("hidden");

    const videoSrc = prod.video_url || prod.preview_url;
    if (ACTIVE_MEDIA === "video" && videoSrc) {
      if (prod.thumbnail_url) {
        vid.setAttribute("poster", prod.thumbnail_url);
      } else {
        vid.removeAttribute("poster");
      }
      if (vid.getAttribute("src") !== videoSrc) {
        vid.setAttribute("src", videoSrc);
      }
      vid.classList.remove("hidden");
    } else if (ACTIVE_MEDIA === "sheet" && prod.sheet_url) {
      img.setAttribute("src", prod.sheet_url);
      img.classList.remove("hidden");
    } else if (prod.thumbnail_url) {
      img.setAttribute("src", prod.thumbnail_url);
      img.classList.remove("hidden");
    } else {
      empty.classList.remove("hidden");
    }
  }

  function renderHistoryTable() {
    if (!STATE) return;
    const q = ($("searchInput").value || "").toLowerCase().trim();
    const rows = (STATE.productions || []).filter((p) => {
      if (!q) return true;
      const igWord = (p.instagram_uploaded || p.instagram_status === "posted_manual") ? "uploaded instagram" : "mark pending";
      return (
        p.concept_title.toLowerCase().includes(q) ||
        p.category.toLowerCase().includes(q) ||
        p.concept_id.toLowerCase().includes(q) ||
        (p.production_status || "").toLowerCase().includes(q) ||
        (p.reference_channel || "").toLowerCase().includes(q) ||
        p.youtube_status.toLowerCase().includes(q) ||
        igWord.includes(q)
      );
    });

    $("historyBody").innerHTML = rows
      .map((p) => {
        const sel = p.concept_id === SELECTED_CID ? "selected-row" : "";
        const thumbHtml = p.thumbnail_url
          ? `<img class="row-thumb" src="${p.thumbnail_url}" alt="thumb" loading="lazy" />`
          : `<div class="row-thumb"></div>`;
        const pubTime = p.published_at ? formatIstTime(p.published_at) : formatIstTime(p.scheduled_for);
        const ytLink = p.youtube_url
          ? `<a href="${p.youtube_url}" target="_blank" rel="noopener" onclick="event.stopPropagation()">Watch Short</a>`
          : `<span class="${statusPillClass(p.youtube_status)}">${p.youtube_status}</span>`;
        const igDone = Boolean(p.instagram_uploaded || p.instagram_status === "posted_manual");
        const igCheckHtml = `<label class="ig-toggle ${igDone ? "is-uploaded" : ""}" title="Check when uploaded to Instagram Reels" onclick="event.stopPropagation()">
          <input type="checkbox" class="ig-checkbox" data-cid="${p.concept_id}" ${igDone ? "checked" : ""} />
          <span class="ig-checkmark" aria-hidden="true"></span>
          <span class="ig-label">${igDone ? "Uploaded" : "Mark"}</span>
        </label>`;
        const errText = p.last_error ? `<span class="pill pill-red" title="${p.last_error}">Error</span>` : "-";
        return `<tr class="${sel}" data-cid="${p.concept_id}">
          <td>${thumbHtml}</td>
          <td><strong>${p.concept_title}</strong><br><span class="muted-small">${p.production_mode === "cinematic_3d" ? "[3D] " : ""}${p.category} • ${p.visual_style}</span></td>
          <td>${p.duration_s ? p.duration_s + "s" : "--"}</td>
          <td><span class="${statusPillClass(p.production_status)}">${p.production_status}</span></td>
          <td>${pubTime}</td>
          <td>${ytLink}</td>
          <td class="td-center">${igCheckHtml}</td>
          <td>${errText}</td>
        </tr>`;
      })
      .join("");

    document.querySelectorAll(".ig-checkbox").forEach((chk) => {
      chk.addEventListener("change", async (e) => {
        e.stopPropagation();
        const cid = chk.getAttribute("data-cid");
        const posted = Boolean(chk.checked);
        await toggleInstagramUploaded(cid, posted);
      });
    });

    document.querySelectorAll("#historyBody tr").forEach((tr) => {
      tr.addEventListener("click", () => {
        SELECTED_CID = tr.getAttribute("data-cid");
        renderInspector();
        renderHistoryTable();
      });
    });

    // Logs tab
    const logItems = (STATE.logs || []).map(
      (l) => `<div class="log-item">[${formatIstTime(l.created_at)}] <strong>${l.platform}:${l.event_type}</strong> (${l.concept_id}) — ${l.message}</div>`
    );
    $("logsList").innerHTML = logItems.join("") || "<div class='muted-small'>No automation events logged yet.</div>";
  }

  async function toggleInstagramUploaded(cid, posted) {
    if (!cid) return;
    REFRESH_EPOCH += 1;
    IN_FLIGHT_IG += 1;
    PENDING_IG.set(cid, posted);

    // Apply optimistic state cleanly in memory before re-rendering
    if (STATE && Array.isArray(STATE.productions)) {
      const target = STATE.productions.find((p) => p.concept_id === cid);
      if (target) {
        target.instagram_uploaded = posted;
        target.instagram_status = posted ? "posted_manual" : "manual_ready";
      }
    }
    const labelEl = document.querySelector(`label.ig-toggle:has(input[data-cid="${cid}"])`);
    if (labelEl) {
      labelEl.classList.toggle("is-uploaded", posted);
      const spanTxt = labelEl.querySelector(".ig-label");
      if (spanTxt) spanTxt.textContent = posted ? "Uploaded" : "Mark";
    }
    renderInspector();

    try {
      const res = await postJson("/api/actions/mark-ig-posted", { concept_id: cid, posted });
      if (res.ok && PENDING_IG.get(cid) === posted) {
        PENDING_IG.delete(cid);
      }
    } catch (err) {
      console.error("Failed to save Instagram status:", err);
    } finally {
      IN_FLIGHT_IG = Math.max(0, IN_FLIGHT_IG - 1);
      if (IN_FLIGHT_IG === 0) {
        await refresh(false);
      }
    }
  }

  async function refresh(isPoll = false) {
    if (isPoll && IN_FLIGHT_IG > 0) return;
    const epochAtStart = REFRESH_EPOCH;
    try {
      const res = await fetch("/api/overview");
      const fresh = await res.json();
      if (epochAtStart !== REFRESH_EPOCH) {
        return; // Discard stale snapshot superseded by a newer user click
      }
      if (fresh && Array.isArray(fresh.productions) && PENDING_IG.size > 0) {
        for (const p of fresh.productions) {
          if (PENDING_IG.has(p.concept_id)) {
            const val = PENDING_IG.get(p.concept_id);
            p.instagram_uploaded = val;
            p.instagram_status = val ? "posted_manual" : "manual_ready";
          }
        }
      }
      STATE = fresh;
      renderOverview();
      renderInspector();
      renderHistoryTable();
    } catch (err) {
      console.error("Refresh failed", err);
    }
  }

  async function postJson(url, body = {}) {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    return { ok: res.ok, status: res.status, data };
  }

  function showNotice(text) {
    const banner = $("jobBanner");
    banner.dataset.pinned = "1";
    banner.textContent = text;
    banner.classList.remove("hidden");
  }

  // Mode A / Mode B UI switcher
  function setMode(mode) {
    const isCin = mode === "cinematic_3d";
    $("btnModeA").classList.toggle("active", !isCin);
    $("btnModeB").classList.toggle("active", isCin);
    $("modeASelectors").classList.toggle("hidden", isCin);
    $("modeAButtons").classList.toggle("hidden", isCin);
    $("modeBPanel").classList.toggle("hidden", !isCin);
    const activeTarget = isCin ? $("modeBPanel") : $("modeAButtons");
    activeTarget.classList.remove("panel-animate");
    void activeTarget.offsetWidth;
    activeTarget.classList.add("panel-animate");
  }
  $("btnModeA").addEventListener("click", () => setMode("ai_shorts"));
  $("btnModeB").addEventListener("click", () => setMode("cinematic_3d"));

  $("btnCinPlan").addEventListener("click", async () => {
    const idea = ($("cinIdeaInput").value || "").trim();
    if (!idea) {
      showNotice("Please enter a video idea first for Mode B Cinematic 3D.");
      return;
    }
    $("btnCinPlan").disabled = true;
    const { ok, data } = await postJson("/api/cinematic/plan", {
      idea,
      reference_channel: $("cinChannelSelect").value,
      target_duration_s: Number($("cinDurationSelect").value || 26),
    });
    $("btnCinPlan").disabled = false;
    if (ok && data.project_id) {
      SELECTED_CID = data.project_id;
      showNotice(`Planned Cinematic 3D project: ${data.title} (${data.scenes.length} scenes)`);
      await refresh();
    } else {
      showNotice(`Plan error: ${data.error || "failed"}`);
    }
  });

  $("btnCinRegen").addEventListener("click", async () => {
    const idea = ($("cinIdeaInput").value || "").trim() || ($("inspectorTitle").textContent || "");
    if (!idea || idea === "No productions yet") {
      showNotice("Enter a video idea or select a Cinematic 3D project to regenerate scenes.");
      return;
    }
    const { ok, data } = await postJson("/api/cinematic/plan", {
      idea,
      reference_channel: $("cinChannelSelect").value,
      target_duration_s: Number($("cinDurationSelect").value || 26),
    });
    if (ok && data.project_id) {
      SELECTED_CID = data.project_id;
      showNotice(`Regenerated new scene manifest & characters: ${data.project_id}`);
      await refresh();
    }
  });

  $("btnCinPreview").addEventListener("click", async () => {
    if (!SELECTED_CID) return;
    delete $("jobBanner").dataset.pinned;
    await postJson("/api/cinematic/preview", { project_id: SELECTED_CID });
    await refresh();
  });

  $("btnCinApprove").addEventListener("click", async () => {
    if (!SELECTED_CID) return;
    const { ok, data } = await postJson("/api/cinematic/approve", { project_id: SELECTED_CID, approved: true });
    showNotice(ok ? `Approved ${SELECTED_CID} for final 1080x1920 render.` : `Approve error: ${data.error}`);
    await refresh();
  });

  $("btnCinFinal").addEventListener("click", async () => {
    if (!SELECTED_CID) return;
    delete $("jobBanner").dataset.pinned;
    await postJson("/api/cinematic/render", { project_id: SELECTED_CID, allow_unapproved: true });
    await refresh();
  });

  $("btnCinAnalyze").addEventListener("click", async () => {
    $("btnCinAnalyze").disabled = true;
    const { ok, data } = await postJson("/api/cinematic/analyze-refs", { frames: 4 });
    $("btnCinAnalyze").disabled = false;
    showNotice(ok ? `Refreshed Style Bibles for ${Object.keys(data.channels || {}).length} channels.` : "Reference scan failed.");
    await refresh();
  });

  // Wire controls
  $("btnGenerate").addEventListener("click", async () => {
    delete $("jobBanner").dataset.pinned;
    await postJson("/api/actions/generate", {
      preview: false,
      category: $("categorySelect").value,
      style: $("styleSelect").value,
      topic_hint: $("topicInput").value.trim(),
    });
    await refresh();
  });

  $("btnPreview").addEventListener("click", async () => {
    delete $("jobBanner").dataset.pinned;
    await postJson("/api/actions/generate", {
      preview: true,
      category: $("categorySelect").value,
      style: $("styleSelect").value,
      topic_hint: $("topicInput").value.trim(),
    });
    await refresh();
  });

  $("btnRenderSelected").addEventListener("click", async () => {
    if (!SELECTED_CID) return;
    delete $("jobBanner").dataset.pinned;
    await postJson("/api/actions/render-selected", {
      concept_id: SELECTED_CID,
      style: $("styleSelect").value,
    });
    await refresh();
  });

  $("btnUploadYoutube").addEventListener("click", async () => {
    if (!SELECTED_CID) return;
    const prod = (STATE?.productions || []).find((p) => p.concept_id === SELECTED_CID);
    const modeTag = prod?.production_mode === "cinematic_3d" ? "Mode B 3D" : "Mode A";
    const privacy = $("privacySelect").value || "public";
    if (!confirm(`Upload [${modeTag}] "${prod?.concept_title || SELECTED_CID}" directly to YouTube (${privacy}) right now?`)) return;
    $("btnUploadYoutube").disabled = true;
    $("btnUploadYoutube").textContent = "Uploading...";
    try {
      const { ok, data } = await postJson("/api/actions/upload-selected", {
        concept_id: SELECTED_CID,
        privacy,
      });
      if (ok && data.youtube_url) {
        showNotice(`Uploaded to YouTube: ${data.youtube_url}`);
      } else if (data.reauth_required || data.status === "reauth_required") {
        showNotice(`YouTube token expired/revoked — click "Re-auth YouTube" button to authorize cleanly, then retry upload.`);
      } else {
        showNotice(`YouTube upload status: ${data.error || data.status || "failed"}`);
      }
    } finally {
      await refresh(false);
    }
  });

  if ($("btnReauthYoutube")) {
    $("btnReauthYoutube").addEventListener("click", async () => {
      delete $("jobBanner").dataset.pinned;
      const { ok, data } = await postJson("/api/actions/auth-youtube", {});
      if (ok) {
        showNotice("Opening Google OAuth authorization in your browser — approve access to refresh youtube_token.json.");
      } else {
        showNotice(`Re-auth error: ${data.error || "busy"}`);
      }
      await refresh(false);
    });
  }

  if ($("btnPublishNow")) {
    $("btnPublishNow").addEventListener("click", async () => {
      const privacy = $("privacySelect").value || "public";
      if (!confirm(`Upload due queued videos directly to YouTube (${privacy}) now?`)) return;
      await postJson("/api/actions/publish-now", { confirm_publish: true, privacy });
      await refresh(false);
    });
  }

  $("btnPauseResume").addEventListener("click", async () => {
    const isPaused = STATE && STATE.automation && STATE.automation.paused;
    await postJson(isPaused ? "/api/actions/resume" : "/api/actions/pause", {});
    await refresh(false);
  });

  $("btnScrollHistory").addEventListener("click", () => {
    $("historySection").scrollIntoView({ behavior: "smooth" });
  });

  $("btnCopyIg").addEventListener("click", async () => {
    const txt = $("detIgCaption").textContent;
    if (navigator.clipboard && txt) {
      await navigator.clipboard.writeText(txt);
      $("btnCopyIg").textContent = "Copied!";
      setTimeout(() => ($("btnCopyIg").textContent = "Copy caption"), 1500);
    }
  });

  $("btnMarkIg").addEventListener("click", async () => {
    if (!SELECTED_CID) return;
    const prod = (STATE?.productions || []).find((p) => p.concept_id === SELECTED_CID);
    const currentlyPosted = Boolean(prod && (prod.instagram_uploaded || prod.instagram_status === "posted_manual"));
    await toggleInstagramUploaded(SELECTED_CID, !currentlyPosted);
  });

  $("searchInput").addEventListener("input", renderHistoryTable);

  document.querySelectorAll(".mini-tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".mini-tab").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      ACTIVE_MEDIA = btn.getAttribute("data-media");
      renderInspector();
    });
  });

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const tab = btn.getAttribute("data-tab");
      $("tabHistory").classList.toggle("hidden", tab !== "history");
      $("tabLogs").classList.toggle("hidden", tab !== "logs");
    });
  });

  refresh(false);
  setInterval(() => refresh(true), 5000);
})();
