-- [gf-offline] Collab events the final client can't show. Only with the collab_events mod on.
-- Dropkick (campaign -46): Campion-46's MissionSpotShow names are language ids, kept as text; the client's
-- OPSPanelMissionBase.RefeshSpecialUI hands that text to Data.GetLang(object), which casts it to int and throws.
-- Here the name is taken out for the call and set afterwards.
-- Event panels from older clients (PatchList loads only the current version's list): ZLS (campaign -57) ran on
-- luapatch 3010 (OPSPanelController, OPSPanelSpot, OPSPanelBackGround, RewardBoxController, HomeController.ShowUI),
-- The Division (-43) on 2060's (the drag along its tilted 3D map, zoom floor, camera, route lines) and Dropkick
-- (-46) on 2070's (camera far clip for its distant model, map list, focus moves); this client's bundle has only 3010
-- and later, so the 2060 / 2070 files come with the mod (mods/collab_events/luapatch). Each runs here in its own
-- globals; a hook calls its version on that event's panel or map, the client's own method elsewhere. Of the loaded
-- patches only 3080 hooks one of these methods (CancelMission), kept below.
-- Gunslinger Girl (campaign -38): the shooting range's targets (enemy team 381503/381504, 5 drones of 1 HP) crash
-- the client when summoned: Gun.UpdateMemberAmount divides by maxLife / number, 0 for them (a divide by zero in
-- GameAssembly, no exception). From a Gunslinger map's start to the next other map, a gun with less HP than
-- members counts its members from its HP; otherwise the client's own count.

if GF_MOD_ON("collab_events") then
	local ok, err = pcall(function()
		local util = require 'xlua.util'
		xlua.private_accessible(CS.OPSPanelMissionBase)
		xlua.private_accessible(CS.OPSPanelController)

		local function panel()
			local ops = CS.OPSPanelController.Instance
			if ops == nil then
				return nil
			end
			local good, active = pcall(function() return ops.gameObject.activeInHierarchy end)
			return (good and active) and ops or nil
		end

		local function campaign_is(id)
			local ops = panel()
			if ops ~= nil and ops.campaionId == id then
				return true
			end
			local good, on = pcall(function()
				local action = CS.GameData.missionAction
				return action ~= nil and action.missionInfo.campaign == id
			end)
			return good and on
		end

		-- A mini-game's panels with their own drawing order (pause menus, Dropkick's recipe page) sat under the
		-- battle screen's: opened, they stopped the game unseen (a player, 2026-12-11). Lifts every one under root,
		-- shown or not, above the battle screen's highest, keeping their order among themselves; says it once.
		local raised_said, raised_by = {}, {}
		-- Spines and effects (renderers the script orders 12-22 against those panels) are lifted by as much, the
		-- ones made later too: each call lifts those still under the lift (the kitchen's chibis were drawn under
		-- its lifted restaurant, a player 2026-12-11)
		function GF_RAISE_RENDERERS(root, name)
			local by = raised_by[name]
			if by == nil or by <= 0 then
				return
			end
			local all = root:GetComponentsInChildren(typeof(CS.UnityEngine.Renderer), true)
			for i = 0, all.Length - 1 do
				local r = all[i]
				if r.sortingOrder < by then
					r.sortingOrder = r.sortingOrder + by
				end
			end
		end
		function GF_RAISE_MINIGAME_UI(root, name)
			local U = CS.UnityEngine
			local mine = root:GetComponentsInChildren(typeof(U.Canvas), true)
			local own, low = {}, nil
			for i = 0, mine.Length - 1 do
				local c = mine[i]
				if c.overrideSorting and c.transform ~= root.transform then
					own[#own + 1] = c
					low = (low == nil or c.sortingOrder < low) and c.sortingOrder or low
				end
			end
			if low == nil then
				return
			end
			local top = -32768
			local all = U.Object.FindObjectsOfType(typeof(U.Canvas))
			for i = 0, all.Length - 1 do
				local c = all[i]
				if not c.transform:IsChildOf(root.transform) and c.sortingOrder > top then
					top = c.sortingOrder
				end
			end
			if low > top then
				return
			end
			local by = top + 1 - low
			raised_by[name] = by
			for _, c in ipairs(own) do
				c.sortingOrder = c.sortingOrder + by
			end
			if not raised_said[name] then
				raised_said[name] = true
				GF_MOD_ERROR("mini-game panels " .. tostring(name), #own .. " raised by " .. by .. " over the battle screen (" .. top .. ")")
			end
		end

		-- A mini-game's parts on the Default layer (0) with a canvas of their own (ZLSR's bar, avatar and pause menu,
		-- the kitchen's background, pause and clock) or a spine (the chibis) went unseen: this client's UI camera
		-- draws only the UI layer (5), and the battle's 3D camera drew the spines far behind (a player, 2026-12-11).
		-- Puts everything under root on root's layer; run again as parts are added. Says it once.
		local layer_said = {}
		function GF_UI_LAYER(root, name, layer)
			layer = layer or root.layer
			if layer ~= CS.UnityEngine.LayerMask.NameToLayer("UI") then
				return
			end
			local all = root:GetComponentsInChildren(typeof(CS.UnityEngine.Transform), true)
			local moved = 0
			for i = 0, all.Length - 1 do
				local go = all[i].gameObject
				if go.layer ~= layer then
					go.layer = layer
					moved = moved + 1
				end
			end
			if moved > 0 and not layer_said[name] then
				layer_said[name] = true
				GF_MOD_ERROR("mini-game layer " .. tostring(name), moved .. " parts put on layer " .. layer)
			end
		end

		-- The battle screen's own timer, DMG panel, skill panel and pause button, hidden as the game's own mini-game
		-- ports do (battle/3030 2020winterMiniGame): over ZLSR's and the kitchen's they took the clicks meant for
		-- the mini-game's pause and clock (a player, 2026-12-11). Says what it hid once.
		local hid_said = {}
		function GF_HIDE_BATTLE_UI(name)
			local hid = {}
			local function off(label, get)
				local good, go = pcall(get)
				if good and go ~= nil and not go:isNull() and go.activeSelf then
					go:SetActive(false)
					hid[#hid + 1] = label
				end
			end
			off("timer", function() return CS.UICoinBattleTimer.Instance.gameObject end)
			off("clock", function() return CS.BattleUIController.Instance.TextTimer.gameObject end)
			-- the clock's frame ("TIME" box) when it holds only the clock and its pictures
			off("clock frame", function()
				local frame = CS.BattleUIController.Instance.TextTimer.transform.parent
				if frame == nil or frame.name == "UI" or frame.childCount > 6 then
					return nil
				end
				return frame.gameObject
			end)
			off("skills", function() return CS.BattleUIManualSkillController.Instance.gameObject end)
			off("DMG button", function() return CS.BattleUIController.Instance.btnDPSSwitch.gameObject end)
			off("DMG", function() return CS.BattleDPSController.Instance.gameObject end)
			off("pause", function() return CS.BattleUIPauseController.Instance.transform:Find("PauseButton").gameObject end)
			if not hid_said[name] then
				hid_said[name] = true
				local frame = "?"
				pcall(function()
					local f = CS.BattleUIController.Instance.TextTimer.transform.parent
					frame = f.name .. " (" .. f.childCount .. " parts)"
				end)
				GF_MOD_ERROR("mini-game battle screen " .. tostring(name), "hid " .. table.concat(hid, ", ") .. "; clock frame " .. frame)
			end
		end

		-- What the first clicks of a mini-game land on (UI raycast, top first): finds what covers its buttons.
		local probes = {}
		function GF_CLICK_PROBE(name)
			if not CS.UnityEngine.Input.GetMouseButtonDown(0) then
				return
			end
			probes[name] = (probes[name] or 0) + 1
			if probes[name] > 6 then
				return
			end
			local ES = CS.UnityEngine.EventSystems
			local data = ES.PointerEventData(ES.EventSystem.current)
			local m = CS.UnityEngine.Input.mousePosition
			data.position = CS.UnityEngine.Vector2(m.x, m.y)
			local results = CS.System.Collections.Generic.List(ES.RaycastResult)()
			ES.EventSystem.current:RaycastAll(data, results)
			local out = {}
			for i = 0, math.min(results.Count, 4) - 1 do
				local r = results[i]
				local go = r.gameObject
				local path = go.name
				local p = go.transform.parent
				if p ~= nil then
					path = p.name .. "/" .. path
				end
				out[#out + 1] = path .. " (order " .. r.sortingOrder .. ")"
			end
			GF_MOD_ERROR("mini-game click " .. tostring(name), string.format("at %.0f,%.0f: ", m.x, m.y)
				.. (#out > 0 and table.concat(out, "; ") or "nothing"))
		end

		-- Dropkick
		util.hotfix_ex(CS.OPSPanelMissionBase, 'RefeshSpecialUI', function(self)
			local names, key, name = nil, self.order, nil
			pcall(function()
				names = CS.OPSPanelController.Instance.currentPanelConfig.spotShowNames
				if names ~= nil and names:ContainsKey(key) and tonumber(names[key]) ~= nil then
					name = names[key]
					names:Remove(key)
				else
					names = nil
				end
			end)
			local good, e = pcall(function() self:RefeshSpecialUI() end)
			if name ~= nil then
				names:Add(key, name)
				pcall(function()
					local label = self.transform:Find("Tex_ChapterName")
					if label ~= nil then
						label:GetComponent(typeof(CS.ExText)).text = CS.Data.GetLang(tonumber(name))
					end
				end)
			end
			if not good then
				GF_MOD_ERROR("event panel names", e)
			end
		end)

		-- Mini-game scripts (battle creations running collaboration/<event>/<script> through LuaUIElement):
		-- their errors reach no log the player sees, so the first error of each function goes to mod_errors.txt
		-- with its traceback. The error is raised again, as before.
		local logged, raised = {}, setmetatable({}, {__mode = "k"})
		local function watched(path, name, fn)
			local where = path .. " " .. name
			local function trace(e)
				if type(e) == "string" and raised[e] then
					return e      -- already logged where it started
				end
				local tb = debug.traceback(tostring(e), 2)
				if not logged[where] then
					logged[where] = true
					GF_MOD_ERROR("mini-game " .. where, tb)
				end
				raised[tb] = true
				return tb
			end
			return function(...)
				local r = table.pack(xpcall(fn, trace, ...))
				if not r[1] then
					error(r[2], 0)
				end
				return table.unpack(r, 2, r.n)
			end
		end
		-- Mini-games written for the old battle engine run a copy ported to this one when the mod has it
		-- (mods/collab_events/luapatch/ported/<name>.lua, the bundle path's last part)
		local function ported(path)
			if type(path) ~= "string" or type(rawget(_G, "GF_OLD_LUA")) ~= "table" then
				return nil
			end
			return GF_OLD_LUA["ported/" .. (path:match("([^/]+)$") or "")]
		end
		util.hotfix_ex(CS.LuaUtility, 'DoStringWithPath', function(luaenv, path, env)
			local src, done = ported(path), nil
			if src ~= nil and type(env) == "table" then
				local chunk, e = load(src, "@" .. path, "t", env)
				if chunk ~= nil then
					local ok, e2 = pcall(chunk)
					done, e = ok, e2
				end
				if not done then
					GF_MOD_ERROR("ported mini-game " .. path, e)
				end
			end
			if done == nil or done == false then
				done = CS.LuaUtility.DoStringWithPath(luaenv, path, env)
			end
			if type(path) == "string" and string.lower(path):find("^collaboration/") and type(env) == "table" then
				local names = {}
				for k, v in pairs(env) do
					if type(v) == "function" and type(k) == "string" then
						names[#names + 1] = k
					end
				end
				for _, k in ipairs(names) do
					env[k] = watched(path, k, env[k])
				end
				-- ZLSR's games run with Unity's clock stopped: timeScale was 0 from their Start on and through the run
				-- (state lines from a player's run, 2026-12-10), and their loop does nothing while Time.deltaTime is 0.
				-- They only stop it themselves in their own pause menu (PauseGame), so outside it it is set back to 1.
				-- Dropkick's kitchen (a player's ingredients never cooked, 2026-12-10) gets the same; its pause
				-- button is OnPauseButton, a toggle
				local lower = string.lower(path)
				if lower:find("^collaboration/zlsr/minigame") or lower:find("^collaboration/dropkickdevil/2021kitchenminigame") then
					local paused, said = false, false
					local restored, borrowed = 0, 0
					local said_keys, said_probe = false, false
					local function run_clock()
						local T = CS.UnityEngine.Time
						if not paused and T.timeScale == 0 then
							T.timeScale = 1
							restored = restored + 1
							if not said then
								said = true
								GF_MOD_ERROR("mini-game clock " .. path, "timeScale was 0 outside its pause menu; set to 1")
							end
						end
					end
					-- if something stops the clock again within the frame, Time.deltaTime stays 0 and their loop
					-- skips the frame: their scripts see the real time since the last frame instead (0 while paused)
					local real = CS
					local Time = setmetatable({}, {
						__index = function(_, k)
							local T = real.UnityEngine.Time
							if k == "deltaTime" then
								local d = T.deltaTime
								if d > 0 or paused then
									return d
								end
								borrowed = borrowed + 1
								return math.min(T.unscaledDeltaTime, 0.1)
							end
							return T[k]
						end,
						__newindex = function(_, k, v) real.UnityEngine.Time[k] = v end,
					})
					local Engine = setmetatable({Time = Time}, {__index = function(_, k) return real.UnityEngine[k] end})
					rawset(env, "CS", setmetatable({UnityEngine = Engine}, {__index = function(_, k) return real[k] end}))
					if type(env.OnPauseButton) == "function" then
						local toggle = env.OnPauseButton
						env.OnPauseButton = function(...)
							paused = not paused
							return toggle(...)
						end
					end
					if type(env.PauseGame) == "function" then
						local pause = env.PauseGame
						local pause_said = false
						env.PauseGame = function(on, ...)
							paused = on and true or false
							local r = table.pack(pause(on, ...))
							if on and not pause_said then
								pause_said = true
								pcall(function() GF_MOD_ERROR("mini-game pause " .. path, look("goPauseMenu") .. "; " .. canvases()) end)
							end
							return table.unpack(r, 1, r.n)
						end
					end
					-- one line ~10 s in: what the bar game (Music) and the dance game (Dance) show; a player saw the
					-- timer count down and nothing else (2026-12-10)
					local calls = 0
					-- keys (the games were made for touch): Do-Re Me holds the microphone on the Up arrow (a press is also
					-- its fever tap; Space is the battle's pause), the dance game's five steps are the arrows and Space /
					-- Enter for the diamond (1-5 too; the user, 2026-12-19), P opens and closes
					-- the game's own pause (its menu didn't show for a player, who was left with a stopped game). Do-Re
					-- Me's marker also stops rising when nothing holds it (2026-12-10)
					local music = lower:find("^collaboration/zlsr/minigamemusic") ~= nil
					local dance = lower:find("^collaboration/zlsr/minigamedance") ~= nil
					local hold, held, key_held, released = nil, false, false, 0
					-- the dance buttons in order: left, up, right, down arrows, then the diamond
					local steps = {LeftArrow = 1, UpArrow = 2, RightArrow = 3, DownArrow = 4, Space = 5, Return = 5, KeypadEnter = 5}
					local function keys()
						local I, K = real.UnityEngine.Input, real.UnityEngine.KeyCode
						if I.GetKeyDown(K.P) and type(env.PauseGame) == "function" then
							env.PauseGame(not paused)
							return
						end
						if paused then
							return
						end
						if music and hold ~= nil then
							local zero = real.UnityEngine.Vector2.zero
							local down = I.GetKey(K.UpArrow)
							if down and not key_held then
								key_held = true
								hold(false, zero)
								if type(env.OnFeverClickButton) == "function" then
									env.OnFeverClickButton()
								end
							elseif not down and key_held then
								key_held = false
								hold(true, zero)
							end
							if held and not key_held and not I.GetMouseButton(0) and I.touchCount == 0 then
								released = released + 1
								hold(true, zero)
							end
						end
						if dance and type(env.OnPlayerActButtonClick) == "function" then
							for n = 1, 5 do
								if I.GetKeyDown(K["Alpha" .. n]) or I.GetKeyDown(K["Keypad" .. n]) then
									env.OnPlayerActButtonClick(n)
								end
							end
							for key, n in pairs(steps) do
								if I.GetKeyDown(K[key]) then
									env.OnPlayerActButtonClick(n)
								end
							end
						end
					end
					-- what a part of the game's UI looks like on screen: shown, size, transparency and drawing order
					-- (a player saw neither Do-Re Me's bar nor either game's pause menu, 2026-12-10)
					local function look(name)
						local go = env[name]
						if go == nil then
							return name .. " missing"
						end
						local U = real.UnityEngine
						local out = {name .. (go.activeInHierarchy and " shown" or " hidden")}
						pcall(function()
							local r = go:GetComponent(typeof(U.RectTransform))
							out[#out + 1] = string.format("size %.0fx%.0f at %.0f,%.0f", r.rect.width, r.rect.height, r.position.x, r.position.y)
						end)
						pcall(function()
							local alpha = 1
							local groups = go:GetComponentsInParent(typeof(U.CanvasGroup), true)
							for i = 0, groups.Length - 1 do
								alpha = alpha * groups[i].alpha
							end
							out[#out + 1] = "alpha " .. string.format("%.2f", alpha)
						end)
						pcall(function()
							local c = go:GetComponentInParent(typeof(U.Canvas))
							out[#out + 1] = "canvas " .. c.name .. " order " .. c.sortingOrder .. " root order " .. c.rootCanvas.sortingOrder
								.. " " .. tostring(c.renderMode)
						end)
						pcall(function()
							local gs = go:GetComponentsInChildren(typeof(U.UI.Graphic), true)
							local shown, clear = 0, 0
							for i = 0, gs.Length - 1 do
								local g = gs[i]
								if g.isActiveAndEnabled then
									shown = shown + 1
									if g.color.a < 0.05 then
										clear = clear + 1
									end
								end
							end
							out[#out + 1] = "graphics " .. shown .. " on (" .. clear .. " clear) of " .. gs.Length
						end)
						return table.concat(out, ", ")
					end
					local function canvases()
						local out = {}
						pcall(function()
							local mine = env.self.gameObject:GetComponentsInChildren(typeof(real.UnityEngine.Canvas), true)
							for i = 0, mine.Length - 1 do
								local c = mine[i]
								out[#out + 1] = c.name .. (c.overrideSorting and " own order " or " order ") .. c.sortingOrder
							end
							local ui = real.BattleUIController.Instance.gameObject:GetComponentsInChildren(typeof(real.UnityEngine.Canvas), false)
							local top = -99999
							for i = 0, ui.Length - 1 do
								if ui[i].sortingOrder > top then
									top = ui[i].sortingOrder
								end
							end
							out[#out + 1] = "battle UI top order " .. top
						end)
						return table.concat(out, "; ")
					end
					local function state()
						local out = {"timeScale " .. tostring(CS.UnityEngine.Time.timeScale), "clock restarted "
							.. restored .. " times, real time used " .. borrowed .. " times in 600 frames"}
						if music then
							out[#out + 1] = "hold seen " .. tostring(hold ~= nil) .. ", stuck holds let go " .. released
							out[#out + 1] = look("sliderMusic")
							out[#out + 1] = look("bestAreaMusicValue")
							out[#out + 1] = canvases()
						end
						if env.sliderMusic ~= nil then
							out[#out + 1] = "cursor " .. tostring(env.sliderMusic:GetComponent(typeof(CS.UnityEngine.UI.Slider)).value)
						end
						if env.bestAreaMusicValue ~= nil then
							out[#out + 1] = "zone width " .. tostring(env.bestAreaMusicValue:GetComponent(typeof(CS.UnityEngine.UI.LayoutElement)).minWidth)
								.. " active " .. tostring(env.bestAreaMusicValue.activeInHierarchy)
						end
						if type(env.dictRangeInfo) == "table" then
							out[#out + 1] = "zone moves " .. #env.dictRangeInfo
						end
						if env.goDanceActionItem ~= nil then
							local holder = env.goDanceActionItem.transform.parent
							out[#out + 1] = "dance items " .. tostring(holder.childCount) .. " holder active " .. tostring(holder.gameObject.activeInHierarchy)
						end
						GF_MOD_ERROR("mini-game state " .. path, table.concat(out, ", "))
					end
					for _, k in ipairs({"Start", "Update"}) do
						local fn = env[k]
						if type(fn) == "function" then
							env[k] = function(...)
								pcall(run_clock)
								if k == "Start" then
									-- the microphone's press/release handler, caught as Start hands it to the button
									if music then
										pcall(util.hotfix_ex, CS.ExButton, 'SetButtonPointerDownUpAction', function(btn, action)
											local function wrapped(isUp, pos)
												held = not isUp
												return action(isUp, pos)
											end
											if hold == nil then
												hold = wrapped
											end
											return btn:SetButtonPointerDownUpAction(wrapped)
										end)
									end
									-- drawn over the battle screen, whose panels otherwise take the presses
									local args = table.pack(...)
									local ok, r = pcall(function() return table.pack(fn(table.unpack(args, 1, args.n))) end)
									if music then
										pcall(xlua.hotfix, CS.ExButton, 'SetButtonPointerDownUpAction', nil)
									end
									if not ok then
										error(r, 0)
									end
									pcall(function() env.self.transform:SetAsLastSibling() end)
									local okr, er = pcall(GF_RAISE_MINIGAME_UI, env.self.gameObject, path)
									if not okr then
										GF_MOD_ERROR("mini-game panels " .. path, er)
									end
									pcall(GF_UI_LAYER, env.self.gameObject, path)
									local okh, eh = pcall(GF_HIDE_BATTLE_UI, path)
									if not okh then
										GF_MOD_ERROR("mini-game battle screen " .. path, eh)
									end
									pcall(CS.BattleLuaUtility.SwitchUIManualPannel, false)
									return table.unpack(r, 1, r.n)
								end
								if k == "Update" then
									local okp, ep = pcall(GF_CLICK_PROBE, path)
									if not okp and not said_probe then
										said_probe = true
										GF_MOD_ERROR("mini-game click " .. path, ep)
									end
									local okk, ek = pcall(keys)
									if not okk and not said_keys then
										said_keys = true
										GF_MOD_ERROR("mini-game keys " .. path, ek)
									end
									calls = calls + 1
									if calls % 30 == 0 then
										pcall(GF_UI_LAYER, env.self.gameObject, path)
									end
									pcall(GF_RAISE_RENDERERS, env.self.gameObject, path)
									if calls == 600 then
										local ok, e = pcall(state)
										if not ok then
											GF_MOD_ERROR("mini-game state " .. path, e)
										end
									end
								end
								return fn(...)
							end
						end
					end
				end
			end
			return done
		end)

		-- Story-only maps (specialType 9, ZLS's "From Griffin with Love") started from the campaign menu went to
		-- the deployment screen, which has no nodes for them (KeyNotFound in CreateMap). The event screen's
		-- SpecialMissionInfoController.GotoDeployment sends startMission without echelons and plays
		-- missionInfo.avgInfo.start (RequestStartMissionHandle: GameData.AnalysisMissionResult, then the AVG);
		-- the campaign menu's button does the same here.
		xlua.private_accessible(CS.GameData)
		local function reply_json(a, b)
			local kind = nil
			pcall(function() kind = a:GetType().Name end)
			if kind == "JsonData" then
				return a
			end
			local text = nil
			pcall(function() text = a.downloadHandler.text end)
			if type(text) ~= "string" and type(b) == "string" then
				text = b
			end
			return type(text) == "string" and CS.ConnectionController.DecodeAndMapJson(text) or nil
		end
		util.hotfix_ex(CS.MissionSelectionMissionDetailController, 'GotoDeployment', function(self)
			local mission = self.mission
			local info = mission ~= nil and mission.missionInfo or nil
			local story = nil
			pcall(function() story = info.avgInfo.start end)
			if info == nil or info.specialType ~= CS.MapSpecialType.Story or type(story) ~= "string" or story == "" then
				return self:GotoDeployment()
			end
			CS.GameData.currentSelectedMissionInfo = info
			local body = string.format('{"mission_id":%d,"spots":[],"squad_spots":[],"ally_id":%d}',
				info.id, CS.GameData.GetCurrentTimeStamp())
			local function done(a, b)
				local ok, e = pcall(function()
					local json = reply_json(a, b)
					if json ~= nil then
						CS.GameData.AnalysisMissionResult(json, true, mission)
					end
					local txt = CS.ResManager.GetObjectByPath("AVGTxt/" .. story, ".txt")
					if txt ~= nil then
						CS.AVGController.Instance.transform:SetParent(CS.CommonController.MainCanvas.transform, false)
						CS.AVGController.Instance:InitializeData(txt)
					end
				end)
				if not ok then
					GF_MOD_ERROR("story map from the campaign menu", e)
				end
			end
			CS.ConnectionController.CreateConnection("Mission/startMission", "", CS.System.Text.StringBuilder(body), done,
				function() end, false)
		end)

		-- The mini-game scripts name two battle classes that later moved into GF.Battle
		-- ("No such type: BattleFrameManager.StopTime" at their Start, so the fight ran on underneath).
		-- GF.Battle.BattleFrameManager.StopTime only sets its own flags, which this engine's fight doesn't read: with
		-- it Dropkick's fight still ran under the kitchen (player report, 2026-12-10). The game's own ports of its
		-- mini-games (luapatch battle/3030) stop the fight with BattleFrameTimer.Instance:StopTime(frames) and
		-- resume it with ResumeStopTime(), so the old names do both here.
		pcall(xlua.private_accessible, CS.GF.Battle.BattleFrameTimer)
		local function fight_timer(stop, frames)
			local timer = CS.GF.Battle.BattleFrameTimer.Instance
			if timer == nil then
				return
			end
			if stop then
				timer:StopTime(frames or 99999)
			else
				timer:ResumeStopTime()
			end
		end
		local function both(what, stop, frames)
			local ok, e = pcall(function()
				local manager = CS.GF.Battle.BattleFrameManager
				if stop then
					manager.StopTime(stop, frames)
				else
					manager.ResumeTime()
				end
			end)
			local ok2, e2 = pcall(fight_timer, stop, frames)
			if not (ok and ok2) then
				GF_MOD_ERROR("mini-game " .. what, tostring(e) .. " / " .. tostring(e2))
			end
		end
		rawset(CS, "BattleFrameManager", setmetatable({
			StopTime = function(stop, frames) both("StopTime", stop, frames) end,
			ResumeTime = function() both("ResumeTime", false) end,
		}, {__index = function(_, k) return CS.GF.Battle.BattleFrameManager[k] end}))
		rawset(CS, "BattleScaler", CS.GF.Battle.BattleScaler)
		-- their ends read enemyTeamHolder.listCharacter, internal in this engine (GunAssembly's ResultEndGame: "attempt
		-- to index a nil value (field 'listCharacter')", so the enemies were never cleared)
		pcall(xlua.private_accessible, CS.GF.Battle.BattleFieldTeamHolderNew)

		-- The doll lookup the mini-games use compares Gun.code, which a skin can change: when it finds no one,
		-- the doll's own code (GunInfo.code) is tried, and the codes present are logged if that fails too.
		xlua.private_accessible(CS.BattleFieldTeamHolder)
		util.hotfix_ex(CS.BattleLuaUtility, 'GetCharacterByCode', function(code)
			local found = CS.BattleLuaUtility.GetCharacterByCode(code)
			if found ~= nil then
				return found
			end
			local seen = {}
			local ok, e = pcall(function()
				local bc = CS.GF.Battle.BattleController.Instance
				for _, holder in ipairs({bc.goFriendlyTeamHolder, bc.goEnemyTeamHolder}) do
					local list = holder ~= nil and holder.listCharacter or nil
					if list ~= nil then
						for i = 0, list.Count - 1 do
							local ch = list[i]
							local gun = ch.gun
							local own = gun ~= nil and gun.info ~= nil and gun.info.code or nil
							seen[#seen + 1] = tostring(gun ~= nil and gun.code) .. "/" .. tostring(own)
							if found == nil and own == code then
								found = ch
							end
						end
					end
				end
			end)
			if found == nil and not logged["lookup " .. tostring(code)] then
				logged["lookup " .. tostring(code)] = true
				GF_MOD_ERROR("mini-game doll lookup", tostring(code) .. " not in the fight; present: "
					.. table.concat(seen, ", ") .. (ok and "" or (" (" .. tostring(e) .. ")")))
			end
			return found
		end)

		-- Event panels of older clients (header): each campaign's files run in their own globals (2060's and 2070's
		-- share names); one hook per method calls the matching campaign's version, else the client's own.
		local ZLS, DIVISION, DROPKICK = -57, -43, -46
		local PANELS = {
			[ZLS] = {files = {"3010/OPSPanelController", "3010/OPSPanelSpot", "3010/OPSPanelBackGround", "3010/RewardBoxController",
			                  "3010/HomeController"}},
			-- fresh: the files run again at each Load. Their Awake hook (which reset their tables) never matches: the
			-- final client sets campaionId after Awake
			[DIVISION] = {files = {"2060/OPSPanelController", "2060/OPSPanelBackGround", "2060/OPSPanelMission2",
			                       "2060/OPSPanelMissionHolder"}, fresh = true},
			[DROPKICK] = {files = {"2070/OPSPanelController", "2070/OPSPanelBackGround", "2070/OPSPanelMissionBase",
			                       "2070/OPSPanelMissionHolder", "2070/OPSPanelSpot", "2070/OPSPanelProcessItem"}, fresh = true},
		}
		-- the 3010 HomeController file is general fixes of its day but for ShowUI; InitUIElements adds 2022's
		-- bikini event button
		local SKIP = {[CS.HomeController] = {SevenLoginHandler = true, OnApplicationFocus = true, CheckPassOrderScaleUI = true,
		                                     InitEmoji = true, OnAVGEnd = true, InitUIElements = true},
		              [CS.HomeUserInfoNewController] = {InitEmoji = true}}
		-- ZLS's Awake only registers more of its hooks and clamps the difficulty; it runs on every panel, as before
		local ALWAYS = {Awake = ZLS}
		local theirs = {}       -- theirs[class][method][campaign] = their function
		local hooked = {}

		-- the loaded 3080 patch's CancelMission / CheckSelectSpotShow pair (no spot reselect while closing a closed
		-- info box); the CancelMission hook below takes the place of its one, so it runs on the other panels
		local spot_show = true
		util.hotfix_ex(CS.OPSPanelController, 'CheckSelectSpotShow', function(self, index, checknull)
			if spot_show then
				self:CheckSelectSpotShow(index, checknull)
			end
		end)
		local FALLBACK = {[CS.OPSPanelController] = {CancelMission = function(self)
			spot_show = self.MissionInfoController.gameObject.activeInHierarchy
			local good, e = pcall(function() self:CancelMission() end)
			spot_show = true
			if not good then
				error(e)
			end
		end}}

		local function original(self, method, ...)
			if string.sub(method, 1, 4) == "get_" then
				return self[string.sub(method, 5)]
			end
			return self[method](self, ...)
		end

		local function matches(camp, self, class, method, ...)
			if class == CS.OPSPanelController and method == "Load" then
				return (...) == camp
			end
			if class == CS.OPSPanelController then
				local good, id = pcall(function() return self.campaionId end)
				if good and id == camp then
					return true
				end
			end
			return campaign_is(camp)
		end

		local reload
		local function hook_for(camp)
			return function(class, method, fn)
				if type(fn) ~= "function" or (SKIP[class] or {})[method] then
					return
				end
				theirs[class] = theirs[class] or {}
				theirs[class][method] = theirs[class][method] or {}
				theirs[class][method][camp] = fn
				hooked[class] = hooked[class] or {}
				if hooked[class][method] ~= nil then
					return
				end
				hooked[class][method] = true
				local good, e = pcall(util.hotfix_ex, class, method, function(self, ...)
					local fns = theirs[class][method]
					for c, _ in pairs(fns) do
						if matches(c, self, class, method, ...) then
							if method == "Load" and PANELS[c].fresh then
								reload(c)
								fns[c](self, ...)
								if PANELS[c].after ~= nil then
									local ok2, e2 = pcall(PANELS[c].after, self, PANELS[c].env)
									if not ok2 then
										GF_MOD_ERROR("event panel " .. c .. " after Load", e2)
									end
								end
								return
							end
							return fns[c](self, ...)
						end
					end
					if ALWAYS[method] ~= nil and fns[ALWAYS[method]] ~= nil and class == CS.OPSPanelController then
						return fns[ALWAYS[method]](self, ...)
					end
					local fallback = (FALLBACK[class] or {})[method]
					if fallback ~= nil then
						return fallback(self, ...)
					end
					return original(self, method, ...)
				end)
				if not good then
					-- a method the final client no longer has
					hooked[class][method] = false
					GF_MOD_ERROR("event panel " .. camp .. " hook " .. method, e)
				end
			end
		end

		-- MoveMissionSpot (the camera to the newest map) threw a NullReference on the ZLS panel before its scripts ran,
		-- and the panel stopped loading; it is only a camera move
		util.hotfix_ex(CS.OPSPanelController, 'MoveMissionSpot', function(self)
			local good, e = pcall(function() self:MoveMissionSpot() end)
			if not good and campaign_is(ZLS) then
				GF_MOD_ERROR("ZLS panel camera", e)
			elseif not good then
				error(e)
			end
		end)

		-- the final client's spotShowInfos entries hold opsMissions (each with missionIds by difficulty) in
		-- place of the missionids lists these scripts read
		local RENAMED = {
			{"for i=0,info.missionids.Count -1 do", "for i=0,info.opsMissions.Count -1 do"},
			{"info.missionids[i][CS.OPSPanelController.difficulty]", "info.opsMissions[i].missionIds[CS.OPSPanelController.difficulty]"},
			-- requests answer with a UnityWebRequest here (text in downloadHandler): ZLS's ranking and restart read
			-- www.text, got nil and the game went back to the login (player report, 2026-12-10)
			{"DecodeAndMapJson(www.text)", "DecodeAndMapJson(GF_WWW_TEXT(www))"},
		}
		local function www_text(www)
			local text = nil
			pcall(function() text = www.downloadHandler.text end)
			if type(text) ~= "string" then
				pcall(function() text = www.text end)
			end
			return text
		end
		-- 2060's OPSPanelController.spineStayMission (gone from this client): where the agents' figures stand, by
		-- -1..-6; kept for the session as the static dictionary was
		local spine_stay = {}
		local SPINE_STAY = setmetatable({}, {
			__index = function(_, k)
				if k == "ContainsKey" then
					return function(_, key) return spine_stay[key] ~= nil end
				elseif k == "Add" then
					return function(_, key, v) spine_stay[key] = v end
				elseif k == "Clear" then
					return function() for key in pairs(spine_stay) do spine_stay[key] = nil end end
				end
				return spine_stay[k]
			end,
			__newindex = function(_, k, v) spine_stay[k] = v end,
		})
		-- 2060's OPSPanelMissionHolder.allowShow (gone too): false while the figures move between maps
		local HOLDER_ALLOW = setmetatable({}, {__mode = "k"})
		local function renamed(src)
			for _, pair in ipairs(RENAMED) do
				local out, at = {}, 1
				while true do
					local s, e = string.find(src, pair[1], at, true)
					if s == nil then break end
					out[#out + 1] = string.sub(src, at, s - 1) .. pair[2]
					at = e + 1
				end
				out[#out + 1] = string.sub(src, at)
				src = table.concat(out)
			end
			return src
		end

		local function load_file(camp, path)
			local P = PANELS[camp]
			if P.loaded[path] ~= nil then
				return P.loaded[path]
			end
			-- this client's bundle has 3010 and later; older ones come with the mod (mods/*/luapatch, put in
			-- GF_OLD_LUA when the patch is built)
			local src = rawget(_G, "GF_OLD_LUA") ~= nil and GF_OLD_LUA[path] or nil
			if src == nil then
				local got, text = pcall(CS.LuaUtility.GetLuaBytesFromResource, path)
				src = got and text or nil
			end
			if type(src) ~= "string" then
				error("missing " .. path)
			end
			local chunk, e = load(renamed(src), "@" .. path, "t", P.env)
			if chunk == nil then
				error(e)
			end
			P.loaded[path] = chunk() or true
			return P.loaded[path]
		end

		local function load_all(camp)
			local P = PANELS[camp]
			local fake_util = setmetatable({hotfix_ex = hook_for(camp)}, {__index = util})
			P.env, P.loaded = setmetatable({}, {__index = _G}), {}
			P.env.GF_WWW_TEXT, P.env.GF_SPINE_STAY = www_text, SPINE_STAY
			P.env.GF_HOLDER_ALLOW = HOLDER_ALLOW
			P.env.require = function(name)
				if name == 'xlua.util' then
					return fake_util
				end
				for _, f in ipairs(P.files) do
					if f == name then
						return load_file(camp, name)
					end
				end
				return require(name)
			end
			for _, f in ipairs(P.files) do
				local good, e = pcall(load_file, camp, f)
				if not good then
					GF_MOD_ERROR("event panel " .. f, e)
				end
			end
		end
		reload = load_all

		-- Division: what their Awake did after Load (camera height and field from Campion-43, the item list, the
		-- opening sound)
		PANELS[DIVISION].after = function(self, env)
			local cfg = self.currentPanelConfig
			if cfg ~= nil then
				local camera = CS.OPSPanelBackGround.Instance.mainCamera
				camera.transform.position = CS.UnityEngine.Vector3(0, 0, cfg.cameraHight)
				camera.fieldOfView = cfg.cameraField
			end
			if env ~= nil and type(env.LoadItemData) == "function" then
				env.LoadItemData()
			end
			if not CS.CommonVideoPlayer.isExist then
				CS.CommonAudioController.PlayUI("UI_Division_OpenScene")
			end
		end

		for camp, _ in pairs(PANELS) do
			load_all(camp)
		end

		-- ZLS's score panel (items 9031 Griffin, 9030 the band) has its ActivityMapConfig line commented out in this
		-- client: "OPSShowItemDeployment|9031,9030|ZombieLandSagaRevenge_DeploymentItems|11267,11268,11269"
		local function zls_scores_on()
			local list = CS.OPSConfig.Instance.opsDeploymentShowItems
			for i = 0, list.Count - 1 do
				if list[i].deploymentprefabUrl == "ZombieLandSagaRevenge_DeploymentItems" then
					return
				end
			end
			local c = CS.OPSConfig.OPSShowItemDeploymentConfig()
			c.deploymentprefabUrl = "ZombieLandSagaRevenge_DeploymentItems"
			c.showItemIds = CS.System.Collections.Generic.List(CS.System.Int32)()
			c.showItemIds:Add(9031)
			c.showItemIds:Add(9030)
			c.showMissionIds = CS.System.Collections.Generic.List(CS.System.Int32)()
			for id = 11267, 11269 do
				c.showMissionIds:Add(id)
			end
			list:Add(c)
		end

		-- the Division maps' item counts (TheDivision_DeploymentItems) are listed by its event screen's script; a map
		-- continued straight from the start screen comes before that screen, so the map lists them too
		util.hotfix_ex(CS.DeploymentUIController, 'LoadItemData', function(self)
			local zok, ze = pcall(zls_scores_on)
			if not zok then
				GF_MOD_ERROR("ZLS scores", "map score panel: " .. tostring(ze))
			end
			local env = PANELS[DIVISION].env
			if env ~= nil and type(env.DivisionItemsOn) == "function" then
				local good, e = pcall(env.DivisionItemsOn)
				if not good then
					GF_MOD_ERROR("Division items", "map item counts: " .. tostring(e))
				end
			end
			self:LoadItemData()
		end)
	end)
	if not ok then
		GF_MOD_ERROR("collab panels", err)
	end
end

-- DJMAX RESPECT (campaigns -19 to -22): the game froze after the band's rhythm battle was won (map 10094, cause not
-- found). Errors between the server's answer and the result screen reach no log there. Each step is noted in
-- mod_errors.txt ("DJMAX result"), and when one breaks the game goes back to the map instead of hanging.
if GF_MOD_ON("collab_events") then
	local ok, err = pcall(function()
		local util = require 'xlua.util'
		local BC = CS.GF.Battle.BattleController
		local Result = CS.BattleResultController
		local Label = CS.BattleResultLabelController
		xlua.private_accessible(BC)
		local broken = false

		local function djmax()
			local good, on = pcall(function()
				local campaign = CS.GameData.missionAction.missionInfo.campaign
				return campaign <= -19 and campaign >= -22
			end)
			return good and on
		end

		local function note(text)
			GF_MOD_ERROR("DJMAX result", text)
		end

		local function leave()
			broken = false
			note("going back to the map")
			local good, e = pcall(function() CS.CommonController.GotoScene("Deployment") end)
			if not good then
				note("could not go back: " .. tostring(e))
			end
		end

		-- call the client's own method; on DJMAX maps its error is written down and kept from stopping the rest
		local function guard(class, name, after)
			util.hotfix_ex(class, name, function(self, ...)
				if not djmax() then
					return self[name](self, ...)
				end
				note(name .. " started")
				local good, e = pcall(self[name], self, ...)
				if good then
					note(name .. " finished")
				else
					broken = true
					note(name .. " failed: " .. tostring(e))
				end
				if after ~= nil then
					after(good)
				end
			end)
		end

		guard(BC, 'RequestBattleFinishHandle', function(good)
			if not good then
				leave()
			end
		end)
		guard(Label, 'UpdateInfo')
		guard(Result, 'Init')
		-- the last step, right after Init
		guard(BC, 'UninitSkillAndUI', function()
			if broken then
				leave()
			end
		end)
	end)
	if not ok then
		GF_MOD_ERROR("DJMAX result", err)
	end
end
