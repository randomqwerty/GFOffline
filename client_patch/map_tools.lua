-- [gf-offline] Map tools: an Undo button on the map screen and Supply all / Supply here buttons on the echelon panel.
-- Each button is a copy of the one it sits beside, with a new onClick so the original's listeners don't come along:
-- Undo right of the planning mode button (DeploymentPlanModeController.btnStartPlan, UI_ExButton_StartPlan of the
-- PlanMode prefab that InitDeployment puts under the map UI's Bottom on every map; the controller itself is kept
-- across scenes, so its Start runs once), Supply all left of the echelon panel's Retreat button
-- (DeploymentTeamInfoController.goLeaveButton). In a parent with a LayoutGroup the copy joins it as the button's
-- neighbour; elsewhere it is offset from the button, again at each refresh (the button's own place can come later).
-- The first time each is made, and at its next refresh, the buttons' paths, siblings and places go to mod_errors.txt
-- ("map tools layout").
--
-- Undo sends Mission/undoOffline (gfserver/map_undo.py) the way the game's own Lua sends its calls:
-- ConnectionController.CreateConnection(name, "", StringBuilder, handler, handler, false). The handler is given
-- JsonData or the UnityWebRequest (its downloadHandler.text is the '#' reply DecodeAndMapJson reads), whichever
-- overload xLua takes; the first reply is logged to mod_errors.txt ("undo reply seen"). Its "redraw" is the map as the login
-- reply has it, and the client's map data is made from it the way GameData.ReadUserInfo does at login: ClearMissionActionData,
-- GameData.listSpotAction from spot_act_info, GameData.missionAction = MissionAction(mission_act_info) and its Read*/Load*
-- calls for the parts it has, and the turn's side (currentTurnBelong, set by the login after them). The units' life,
-- exp, ammo and rations, the item counts (Fairy Command points, combat reports) and the player's resources are put back
-- in the client's own records (GameData.listGun, listSangvisGun, listFairy, dictTeam, listSquad, listVehicle, SetItem,
-- userInfo), and dolls, Coalition units and equipment the undone battles gave are taken out. Then the Deployment
-- scene is loaded again, as after a battle, and draws the map from that data. No login. (ResCenter.LoadSceneAsync:
-- ResCenter.LoadScene does nothing when asked for the scene already open.) Its InitTeamSpots first takes off every
-- echelon that left its spot, so each is made again on the spot it is back on.
-- When the reply has no "redraw" (the undo took back more than that; its "relogin_for" lists what, logged as
-- "undo relogin") or the redraw fails,
-- the game logs in again (ConnectionController.ReLogin) and LoginController.EnterGame opens the map from the login reply;
-- the login screen's tap is made for the player (gf_undo_relogin.txt next to the game data marks it).
-- {"undone": 0, "reason"} shows the reason.
--
-- Supply all fills every unit of ours on the selected node and on the nodes of ours chained to it through linked nodes
-- (SpotInfo.stringRoute, two-way links only) that each hold one of our units, where it needs supply and can be paid for
-- (CheckTeamNeedCanSupply). Mobile Armor is supplied only on a heavy heliport and doesn't pass the chain on. (The game's
-- own supply is only on a supply node of ours: DeploymentController.CanSupply.) Mission/undoGroupOffline goes first, so
-- the server keeps one undo step for all of them. They go in the client's own supply queue
-- (queueTeamToSupply) and AutoSupply sends them one at a time: RequestSupplyHandle calls AutoSupply again after each
-- reply, as for the game's own auto supply (SupplyAllEvent). The usual supply button is unchanged.
-- Supply here (beside Retreat, off a supply node) fills the selected doll, Coalition or HOC unit when it is linked to a
-- supply node of ours the same way; not Mobile Armor. The HOC panel gets its own small copies (sync_squad).
--
-- xLua: C# indexers are obj[i] (no get_Item method); JsonData keys are read with GetValue; tostring() of a C# object
-- adds ": <hash>", so values are read with ToString().

do
	local ok, err = pcall(function()
		local util = require 'xlua.util'
		local U = CS.UnityEngine
		local Info = CS.DeploymentTeamInfoController
		local Plan = CS.DeploymentPlanModeController
		local Conn = CS.ConnectionController
		xlua.private_accessible(Info)
		xlua.private_accessible(Plan)
		xlua.private_accessible(Conn)

		local UNDO_CALL = "Mission/undoOffline"
		local GROUP_CALL = "Mission/undoGroupOffline"
		local MARKER = U.Application.dataPath .. "/../gf_undo_relogin.txt"
		local File = CS.System.IO.File
		local GAP = 12

		local function tip(text)
			pcall(function() CS.CommonController.LightMessageTips(text) end)
		end

		local function guarded(where, fn)
			return function(...)
				local good, e = pcall(fn, ...)
				if not good then
					GF_MOD_ERROR(where, e)
				end
			end
		end

		local function path_of(t)
			local parts = {}
			while t ~= nil do
				table.insert(parts, 1, t.name)
				t = t.parent
			end
			return table.concat(parts, "/")
		end

		local function describe(go)
			local r = go:GetComponent(typeof(U.RectTransform))
			local out = {string.format("%s active=%s pos=(%.0f,%.0f) size=(%.0f,%.0f) anchors=(%.2f,%.2f)-(%.2f,%.2f) pivot=(%.2f,%.2f)",
				path_of(go.transform), tostring(go.activeInHierarchy), r.anchoredPosition.x, r.anchoredPosition.y, r.rect.width, r.rect.height,
				r.anchorMin.x, r.anchorMin.y, r.anchorMax.x, r.anchorMax.y, r.pivot.x, r.pivot.y)}
			local texts = go:GetComponentsInChildren(typeof(U.UI.Text), true)
			for i = 0, texts.Length - 1 do
				local t = texts[i]
				out[#out + 1] = string.format("text %s=%q color=%s", t.name, tostring(t.text), t.color:ToString())
			end
			local parent = r.parent
			if parent ~= nil then
				local layout = parent:GetComponent(typeof(U.UI.LayoutGroup))
				out[#out + 1] = "parent layout=" .. (layout ~= nil and layout:GetType().Name or "none")
				local names = {}
				for i = 0, parent.childCount - 1 do
					local c = parent:GetChild(i)
					names[#names + 1] = c.name .. (c.gameObject.activeSelf and "" or "(off)")
				end
				out[#out + 1] = "siblings " .. table.concat(names, ", ")
			end
			return table.concat(out, "; ")
		end

		local function log_layout(what, copy)
			pcall(function()
				GF_MOD_ERROR("map tools layout", what .. ": source " .. describe(copy.source) .. " | copy " .. describe(copy.go))
			end)
		end

		-- the copy's place: in a LayoutGroup, the sibling next to source; elsewhere offset by its size, GAP apart
		local function follow(copy)
			local from = copy.source:GetComponent(typeof(U.RectTransform))
			local rect = copy.go:GetComponent(typeof(U.RectTransform))
			if copy.place ~= nil then
				copy.place(copy, from, rect)
			elseif copy.in_layout then
				-- SetSiblingIndex takes the copy out before it puts it back
				local at, mine = from:GetSiblingIndex(), rect:GetSiblingIndex()
				local want
				if copy.dx > 0 then
					want = mine > at and at + 1 or at
				else
					want = mine < at and at - 1 or at
				end
				if mine ~= want then
					rect:SetSiblingIndex(want)
				end
			else
				local p, size = from.anchoredPosition, from.rect
				rect.anchoredPosition = U.Vector2(p.x + copy.dx * (size.width + GAP), p.y + copy.dy * (size.height + GAP))
			end
			copy.go:SetActive(copy.source.activeSelf)
			if copy.logs > 0 then
				copy.logs = copy.logs - 1
				log_layout(copy.go.name .. (copy.logs == 1 and " made" or " refreshed"), copy)
			end
		end

		-- a copy of source beside it (dx, dy: -1, 0 or 1), every label of it set to label, clicks going to on_click;
		-- place(copy, source rect, copy rect), when given, puts it instead (outside any layout)
		local logged = {}
		local function copy_beside(source, name, label, dx, dy, on_click, place)
			source = source.gameObject
			local go = U.Object.Instantiate(source)
			go.name = name
			local from = source:GetComponent(typeof(U.RectTransform))
			go:GetComponent(typeof(U.RectTransform)):SetParent(from.parent, false)
			local copy = {go = go, source = source, dx = dx, dy = dy, place = place, logs = logged[name] and 0 or 2}
			logged[name] = true
			copy.in_layout = place == nil and from.parent ~= nil and from.parent:GetComponent(typeof(U.UI.LayoutGroup)) ~= nil
			if not copy.in_layout then
				local layout = go:GetComponent(typeof(U.UI.LayoutElement))
				if layout == nil then
					layout = go:AddComponent(typeof(U.UI.LayoutElement))
				end
				layout.ignoreLayout = true
			end
			local button = go:GetComponentInChildren(typeof(U.UI.Button), true)
			button.onClick = U.UI.Button.ButtonClickedEvent()
			button.interactable = true
			pcall(function() button.action = nil end)        -- ExButton's own click action
			pcall(function() button.isDisable = false end)
			button.onClick:AddListener(on_click)
			local texts = go:GetComponentsInChildren(typeof(U.UI.Text), true)
			local labelled = false
			for i = 0, texts.Length - 1 do
				local t = texts[i]
				pcall(function() t.HasTextId = false; t.mStartID = 0; t.mXMLID = "" end)    -- ExText: no game text over ours
				if t.text ~= nil and t.text ~= "" then           -- the label and any shadow or outline copy of it
					t.text = label
					labelled = true
				end
			end
			if not labelled and texts.Length > 0 then
				texts[0].text = label
			end
			follow(copy)
			return copy
		end

		-- ------------------------------------------------------------ undo

		-- JsonData helpers: a key's value or nil, a number, each item of a list. The client's JsonData answers a
		-- missing key with JsonData(0), so presence is checked first (Contains).
		local function get(j, k)
			if j == nil then
				return nil
			end
			local good, v = pcall(function()
				if j.IsObject and j:Contains(k) then
					return j:GetValue(k)
				end
			end)
			if good then
				return v
			end
			return nil
		end
		local function num(j, k)
			local v = get(j, k)
			return v ~= nil and tonumber(v:ToString()) or nil
		end
		local function each(j, fn)
			if j ~= nil then
				for i = 0, j.Count - 1 do
					fn(j[i])
				end
			end
		end

		local GD = CS.GameData

		local function put_units(r)
			each(get(r, "guns"), function(g)
				local gun = GD.listGun:GetDataById(num(g, "id"))
				if gun ~= nil then
					gun.life = num(g, "life")
					gun.ammo = num(g, "ammo")
					gun.mre = num(g, "mre")
					pcall(function() gun.experience = num(g, "exp") end)
					pcall(function() gun:set_level(num(g, "level")) end)
					pcall(function() gun:set_favor(num(g, "favor")) end)
				end
			end)
			each(get(r, "fairies"), function(f)
				local fairy = GD.listFairy:GetDataById(num(f, "id"))
				if fairy ~= nil then
					pcall(function() fairy.exp = num(f, "exp") end)
					pcall(function() fairy.level = num(f, "level") end)
				end
			end)
			-- Coalition echelons: the team record (listSangvisDynamicTeamInfo, by teamId) and its SangvisTeam in dictTeam
			each(get(r, "sangvis"), function(t)
				local id, ammo, mre = num(t, "id"), num(t, "ammo"), num(t, "mre")
				local infos = GD.listSangvisDynamicTeamInfo
				for i = 0, infos.Count - 1 do
					local info = infos:GetDataByIndex(i)
					if info ~= nil and info.teamId == id then
						info.ammo, info.mre = ammo, mre
					end
				end
				pcall(function()
					local found, team = GD.dictTeam:TryGetValue(id)
					if found and team ~= nil and team:GetType().Name == "SangvisTeam" then
						team.ammo, team.mre = ammo, mre
					end
				end)
			end)
			each(get(r, "sangvis_units"), function(u)
				local unit = GD.listSangvisGun:GetDataById(num(u, "id"))
				if unit ~= nil then
					unit.life = num(u, "life")
					pcall(function() unit.experience = num(u, "exp") end)
					pcall(function() unit:set_level(num(u, "level")) end)
					pcall(function() unit:set_favor(num(u, "favor")) end)
				end
			end)
			-- squads and vehicles: supplies, and life, exp and vehicle energy where the record changed
			for key, list in pairs({squads = "listSquad", vehicles = "listVehicle"}) do
				each(get(r, key), function(u)
					local unit = GD[list]:GetDataById(num(u, "id"))
					if unit ~= nil then
						for _, k in ipairs({"ammo", "mre", "life", "exp", "level", "energy", "energyExr"}) do
							local v = num(u, k)
							if v ~= nil then
								pcall(function() unit[k] = v end)
							end
						end
					end
				end)
			end
			-- every item whose count changed (Fairy Command points, combat reports, drops), as the login sets them
			each(get(r, "items"), function(it)
				GD.SetItem(num(it, "item_id"), num(it, "number"))
			end)
			for key, list in pairs({remove_guns = "listGun", remove_equips = "listEquip", remove_sangvis = "listSangvisGun"}) do
				each(get(r, key), function(id)
					GD[list]:Remove(tonumber(id:ToString()))
				end)
			end
			local user, info = get(r, "user"), GD.userInfo
			if user ~= nil and info ~= nil then
				for _, k in ipairs({"mp", "ammo", "mre", "part", "gem"}) do
					pcall(function() info["set_" .. k](info, num(user, k)) end)
				end
				pcall(function() info.core = num(user, "core") end)
				pcall(function() info.Exp = num(user, "exp") end)
				pcall(function() info.level = num(user, "level") end)
			end
		end

		local undo_buffs_note = nil      -- what put_map cleared, logged with the redraw's buff pass
		-- the map part of GameData.ReadUserInfo, in its order
		local function put_map(map)
			local act, spots = get(map, "mission_act_info"), get(map, "spot_act_info")
			if act == nil or spots == nil then
				error("the undo reply has no map")
			end
			-- the units keep their buffs (BuffAction, with the skills they carry) in their own lists, which a new
			-- MissionAction doesn't reach: each old one is cleared off its unit first (ZLS: Yugiri's buff stayed on
			-- Sakura and her skill stayed spent after an undo)
			local cleared, failed = 0, nil
			pcall(function()
				local old = GD.missionAction
				local all = old ~= nil and old.allBuffAction or nil
				local buffs = {}
				if all ~= nil then
					for i = 0, all.Count - 1 do buffs[#buffs + 1] = all[i] end
				end
				for _, b in ipairs(buffs) do
					local ok, e = pcall(function() b:Clear() end)
					if ok then cleared = cleared + 1 elseif failed == nil then failed = tostring(e) end
				end
			end)
			undo_buffs_note = "old buffs cleared " .. cleared .. (failed and (", first failure: " .. failed) or "")
			GD.ClearMissionActionData()
			local list = GD.listSpotAction
			list:Clear()
			each(spots, function(s) list:Add(CS.SpotAction(s), -1) end)
			local ma = CS.MissionAction(act)
			GD.missionAction = ma
			local turn = num(act, "turn_belong")
			if turn ~= nil then
				ma.currentTurnBelong = turn
			end
			-- each loading step on its own: one that throws (a special spot's effect played before the scene is back:
			-- SpecialSpotAction.PlayEffect, undoing a swap on 10777) is logged and the rest still load; the scene reload
			-- after draws the map from the data
			local function step(name, fn)
				local ok, e = pcall(fn)
				if not ok then
					pcall(GF_MOD_ERROR, "undo redraw step " .. name, tostring(e))
				end
			end
			-- each part where the login has it; read from the map's top level too, where the server also puts some
			local function part(key, fn)
				local v = get(act, key)
				if v == nil then
					v = get(map, key)
				end
				if v ~= nil then
					step(key, function() fn(v) end)
				end
			end
			part("spots_change", function(v) ma:ReadChangeSpot(v) end)
			part("enemy_instance_info", function(v) ma:ReadEnemyTeamData(v, true) end)
			part("ally_instance_info", function(v) ma:ReadAllyTeamData(v, true) end)
			part("friend_act_info", function(v) ma:ReadMission_Friend_info(v) end)
			part("building_info", function(v) ma:ReadBuildingAction(v, true) end)
			part("squad_info", function(v) ma:ReadSquadTeam(v, true) end)
			part("vehicle_info", function(v) ma:ReadVehicleTeam(v, true) end)
			part("sangvis_teams_info", function(v) ma:ReadSangvisTeam(v, true) end)
			part("special_skill_102_enemy", function(v) ma:ReadStealData(v, true) end)
			part("spot_trans_info", function(v) ma:LoadSpotTransData(v, true) end)
			step("LoadRangeAttackData", function() ma:LoadRangeAttackData(act, true) end)
			step("LoadDieEnemy", function() ma:LoadDieEnemy(act, true) end)
			step("LoadTeleportData", function() ma:LoadTeleportData(act, true) end)
			-- no effect playback (playRightNow false): a special spot's effect played before the scene is back threw out of
			-- the redraw (SpecialSpotAction.PlayEffect, undoing a swap on 10777)
			step("LoadSkillData", function() ma:LoadSkillData(act, true, true, true, false) end)
			step("LoadBattleEnvironment", function() ma:LoadBattleEnvironment(act) end)
			step("LoadTriggerDisplay", function() ma:LoadTriggerDisplay(act, true) end)
		end

		local function relogin()
			pcall(File.WriteAllText, MARKER, tostring(os.time()))
			Conn.ReLogin()
		end

		-- set by a redraw for the next DeploymentController.InitTeamSpots (hooked below)
		local teams_moved = false

		local function undone(json)
			local r = get(json, "redraw")
			if r == nil then
				-- what the redraw can't put back, as the server lists it
				pcall(function() GF_MOD_ERROR("undo relogin", get(json, "relogin_for"):ToJson()) end)
				tip("Undone. This one took back more than the map, so the game logs in again...")
				return relogin()
			end
			local good, e = pcall(function()
				put_map(get(r, "map"))
				put_units(r)
				teams_moved = true
				CS.ResCenter.instance:LoadSceneAsync("Deployment", false)
			end)
			if not good then
				GF_MOD_ERROR("undo redraw", e)
				tip("Undone. The map couldn't be redrawn here, so the game logs in again...")
				return relogin()
			end
			tip("Undone (" .. tostring(num(json, "left") or 0) .. " more can be undone).")
		end

		-- the reply as JsonData, whichever handler xLua bound the Lua function to: JsonResultHandler (JsonData),
		-- JsonWWWResultHandler (JsonData, text) or WWWResultHandler (the UnityWebRequest: downloadHandler.text)
		local function reply_json(a, b)
			local kind = type(a)
			pcall(function() kind = a:GetType().Name end)
			if kind == "JsonData" then
				return a, kind
			end
			local text = nil
			pcall(function() text = a.downloadHandler.text end)
			if type(text) ~= "string" then
				pcall(function() text = a.text end)
			end
			if type(text) ~= "string" and type(b) == "string" then
				text = b
			end
			if type(text) ~= "string" then
				return nil, kind
			end
			return Conn.DecodeAndMapJson(text), kind
		end

		-- the first reply of a game session goes to mod_errors.txt ("undo reply seen"), as the client gave it
		local reply_logged = false
		local function log_reply(kind, json)
			if reply_logged then
				return
			end
			reply_logged = true
			pcall(function()
				local s = json ~= nil and json:ToJson() or "nil"
				GF_MOD_ERROR("undo reply seen", "handler arg " .. tostring(kind) .. ": " .. string.sub(s, 1, 800))
			end)
		end

		local busy = false
		local function undo_now()
			if busy then
				return
			end
			busy = true
			local good, e = pcall(function()
				Conn.CreateConnection(UNDO_CALL, "", CS.System.Text.StringBuilder("{}"), guarded("undo reply", function(a, b)
					busy = false
					local json, kind = reply_json(a, b)
					log_reply(kind, json)
					if json == nil then
						tip("Undo: the server's reply couldn't be read. Log in again to see the map as it is.")
					elseif num(json, "undone") == 1 then
						undone(json)
					else
						local why = get(json, "reason")
						tip(why ~= nil and why:ToString() or "Nothing to undo.")
					end
				end), guarded("undo failed", function() busy = false; tip("Undo failed.") end), false)
			end)
			if not good then
				busy = false
				error(e)
			end
		end

		-- one per map: the planning mode button is made again by every InitDeployment
		local undo_of = setmetatable({}, {__mode = "k"})
		-- made or brought up to date from InitDeployment and RefreshPlanUI: a map restarted from one reopened at login
		-- refreshes the planning buttons without InitDeployment (the user)
		local function undo_button(self)
			local start = self.btnStartPlan
			if start == nil then
				error("no planning mode button")
			end
			local copy = undo_of[start]
			if copy ~= nil and (copy.go == nil or not pcall(function() return copy.go.transform.parent end)) then
				copy = nil
			end
			if copy == nil then
				undo_of[start] = copy_beside(start, "GFUndo", "Undo", 1, 0, guarded("undo", undo_now))
			else
				follow(copy)
			end
		end
		util.hotfix_ex(Plan, 'InitDeployment', function(self)
			self:InitDeployment()
			guarded("undo button", function() undo_button(self) end)()
		end)
		util.hotfix_ex(Plan, 'RefreshPlanUI', function(self)
			self:RefreshPlanUI()
			guarded("undo button", function()
				if self.btnStartPlan ~= nil then
					undo_button(self)
				end
			end)()
		end)

		-- The map's echelons are kept across the scene load. InitTeamSpots goes through the spots in turn: the spot's
		-- CheckDeleteTeam takes off the echelon its data no longer has, then an echelon its data has is made unless it is
		-- still on the map. An undone echelon can be back on a spot that comes before the one it left: there it is still
		-- on the map, so it isn't made, then the spot it left takes it off. So after a redraw every spot is checked first
		-- (as the game's loop: those in missionAction.growSpots aren't). Logged once ("undo redraw teams").
		local Deploy = CS.DeploymentController
		xlua.private_accessible(Deploy)

		local teams_logged = false
		util.hotfix_ex(Deploy, 'InitTeamSpots', function(self)
			local redrawn = teams_moved
			if teams_moved then
				teams_moved = false
				guarded("undo redraw teams", function()
					local mine = function()
						local bg = CS.DeploymentBackgroundController.Instance
						return bg ~= nil and bg.playerTeams ~= nil and bg.playerTeams.Count or -1
					end
					local before, checked = mine(), 0
					local grow = GD.missionAction ~= nil and GD.missionAction.growSpots or nil
					local list = GD.listSpotAction
					for i = 0, list.Count - 1 do
						local action = list:GetDataByIndex(i)
						if action ~= nil and action.spot ~= nil and not (grow ~= nil and grow:Contains(action)) then
							action.spot:CheckDeleteTeam()
							checked = checked + 1
						end
					end
					if not teams_logged then
						teams_logged = true
						GF_MOD_ERROR("undo redraw teams", "spots checked " .. checked .. ", our echelons on the map " .. before .. " -> " .. mine())
					end
				end)()
			end
			self:InitTeamSpots()
			if redrawn then
				-- the redraw keeps the map's pieces: a unit that left (a retreated ally) isn't made again and a building
				-- keeps its old state (no skill button), so every spot remakes its own from the redrawn data (map 10775)
				guarded("undo redraw pieces", function()
					local grow = GD.missionAction ~= nil and GD.missionAction.growSpots or nil
					local list, bad = GD.listSpotAction, nil
					for i = 0, list.Count - 1 do
						local action = list:GetDataByIndex(i)
						local spot = action ~= nil and action.spot or nil
						if spot ~= nil and not (grow ~= nil and grow:Contains(action)) then
							for _, step in ipairs({"CheckTeam", "CheckBuild", "CheckBuildShow", "CheckAllEffects"}) do
								local ok, e = pcall(function() spot[step](spot) end)
								if not ok and bad == nil then bad = step .. ": " .. tostring(e) end
							end
						end
					end
					pcall(function() self:CheckBuild() end)
					-- each unit drops the buffs the restored map doesn't have (a performer's "performed this turn" 570003
					-- kept her ZLS skill spent) and takes up its restored ones (and the skills they carry)
					local stale, units, repointed, attached = 0, 0, 0, 0
					pcall(function()
						local now = {}
						local all = GD.missionAction.allBuffAction
						for i = 0, all.Count - 1 do now[all[i]] = true end
						local bg = CS.DeploymentBackgroundController.Instance
						for _, key in ipairs({"allyTeams", "playerTeams", "enemyTeams", "squadTeams", "sangvisTeams", "vehicleTeams"}) do
							local teams = bg[key]
							for i = 0, teams.Count - 1 do
								pcall(function()
									local team = teams[i]
									units = units + 1
									for _, field in ipairs({"allListBuffAction", "currentListBuffAction"}) do
										local list = team[field]
										for j = list.Count - 1, 0, -1 do
											local b = list[j]
											if not now[b] then
												pcall(function() if b.iconObj ~= nil then CS.UnityEngine.Object.Destroy(b.iconObj) end end)
												pcall(function() if b.simpleiconObj ~= nil then CS.UnityEngine.Object.Destroy(b.simpleiconObj) end end)
												list:RemoveAt(j)
												stale = stale + 1
											end
										end
									end
									-- a force's controller still holds the force record the undo replaced; its restored buffs
									-- (Yugiri's 570070, which carries her ZLS skill) attach only to the record they name
									-- and the new record links back to its controller (DeploymentTeam.teamcontrol): a buff finds its
									-- unit through it (BuffAction.get_Team), so one given after the undo (Yugiri's on Sakura) showed nowhere
									for _, pair in ipairs({{"allyTeams", "allyTeam", "listAllyTeams"}, {"enemyTeams", "enemyTeam", "listEnemyTeams"}}) do
										if key == pair[1] and team[pair[2]] ~= nil then
											local fresh = GD.missionAction[pair[3]]:GetDataById(team[pair[2]].instanceId)
											if fresh ~= nil then
												if fresh ~= team[pair[2]] then
													team[pair[2]] = fresh
													repointed = repointed + 1
												end
												fresh.teamcontrol = team
											end
										end
									end
									team:FindBuffAction()
									-- FindBuffAction attached none (undo skill check, 2026-12-19: force 5 had no buffs, so no skill):
									-- each restored buff naming this force goes on its lists itself
									if key == "allyTeams" and team.allyTeam ~= nil then
										local id = team.allyTeam.instanceId
										for b, _ in pairs(now) do
											if b.allyInstanceId == id and not team.allListBuffAction:Contains(b) then
												b.team = team
												team.allListBuffAction:Add(b)
												pcall(function()
													if not team.currentListBuffAction:Contains(b) then team.currentListBuffAction:Add(b) end
												end)
												pcall(function() b:RefreshUI(false) end)
												attached = attached + 1
											end
										end
									end
								end)
							end
						end
					end)
					pcall(GF_MOD_ERROR, "undo buffs", tostring(undo_buffs_note) .. "; units " .. units .. ", stale buffs taken off " .. stale .. ", forces given their new record " .. repointed .. ", buffs attached " .. attached)
					-- a map's item panel (ZLS's scores) shows the item counts the undo set again
					pcall(function() CS.DeploymentUIController.Instance:RefreshItemUI() end)
					-- a building's skill buttons come with a unit's arrival on it (its DeploymentBuildingController.CheckControlUI
					-- -> DeploymentController.CheckBuildActionSkill)
					local bg = CS.DeploymentBackgroundController.Instance
					local shown = {}
					for _, key in ipairs({"playerTeams", "sangvisTeams", "vehicleTeams"}) do
						pcall(function()
							local teams = bg[key]
							for i = 0, teams.Count - 1 do
								local team = teams[i]
								local spot = team.currentSpot
								if spot ~= nil and spot.spotAction ~= nil and spot.spotAction.buildingAction ~= nil then
									local ok, e = pcall(function()
										local ctl = spot.buildControl
										pcall(function() ctl:RefreshController(false) end)
										local skills = ctl:CheckControlUI(team)
										local n = skills ~= nil and skills.Count or -1
										if n > 0 then
											pcall(function() self:CheckBuildActionSkill(team, skills) end)
											local ui = CS.DeploymentUIController.Instance
											local okui, eui = pcall(function() ui:ShowBuildSkill(skills) end)
											if not okui then GF_MOD_ERROR("undo building skills", "ShowBuildSkill: " .. tostring(eui)) end
										end
										return n
									end)
									shown[#shown + 1] = key .. " skills " .. tostring(e) .. (ok and "" or " (error)")
								end
							end
						end)
					end
					for _, s in ipairs(shown) do
						if s:find("(error)", 1, true) then GF_MOD_ERROR("undo building skills", s) end
					end
					if bad ~= nil then GF_MOD_ERROR("undo redraw pieces", bad) end
				end)()
			end
		end)

		local Login = CS.LoginController
		xlua.private_accessible(Login)
		util.hotfix_ex(Login, 'OnRequestServerListHandle', function(self, servers)
			self:OnRequestServerListHandle(servers)
			local good, e = pcall(function()
				if File.Exists(MARKER) then
					local when = tonumber(File.ReadAllText(MARKER)) or 0
					File.Delete(MARKER)
					if os.time() - when <= 120 then
						self:ClickLogin()
					end
				end
			end)
			if not good then
				GF_MOD_ERROR("undo login", e)
			end
		end)

		-- ------------------------------------------------------------ supply all

		local function route(spot)
			local ids = {}
			local text = ""
			pcall(function() text = spot.spotInfo.stringRoute or "" end)
			for id in string.gmatch(tostring(text), "%d+") do
				ids[tonumber(id)] = true
			end
			return ids
		end

		local HEAVY_HELIPORT = 7       -- SpotAction.currentSpotType

		local function is_vehicle(spot)
			local name = ""
			pcall(function() name = spot.currentTeam:GetType().Name end)
			return name == "DeploymentVehicleTeamController"
		end

		local function spot_type(spot)
			local t = nil
			pcall(function() t = spot.spotAction.currentSpotType:GetHashCode() end)
			return t
		end

		local function ours(spot)
			local good, yes = pcall(function() return spot.currentTeam ~= nil and spot:HasFriendlyTeam() end)
			return good and yes
		end

		-- every node and its routes. SpotInfo.stringRoute lists where a unit can move from the node, so a two-way link is
		-- on both nodes' routes and a one-way link on one only.
		local function routes_of(center)
			local all, routes = {}, {}
			local list = CS.DeploymentBackgroundController.Instance.listSpot
			for i = 0, list.Count - 1 do
				local s = list[i]
				if s ~= nil then
					all[#all + 1] = s
					routes[s] = route(s)
				end
			end
			routes[center] = routes[center] or route(center)
			return all, routes
		end

		local function two_way(routes, a, b)
			return routes[a][b.spotInfo.id] and routes[b][a.spotInfo.id]
		end

		-- the node, then every node of ours chained to it through two-way links (one-way links don't count) that hold one
		-- of our units. Mobile Armor doesn't pass the chain on.
		local function reach(center)
			local all, routes = routes_of(center)
			local out, seen, todo = {}, {[center] = true}, {center}
			while #todo > 0 do
				local s = table.remove(todo, 1)
				out[#out + 1] = s
				if s == center or not is_vehicle(s) then
					for _, n in ipairs(all) do
						if not seen[n] and two_way(routes, s, n) and ours(n) then
							seen[n] = true
							todo[#todo + 1] = n
						end
					end
				end
			end
			return out
		end

		-- Mobile Armor is supplied only on a heavy heliport
		local function needs_supply(spot)
			if not ours(spot) or (is_vehicle(spot) and spot_type(spot) ~= HEAVY_HELIPORT) then
				return false
			end
			local good, yes = pcall(Info.CheckTeamNeedCanSupply, spot.currentTeam, false)
			return good and yes
		end

		local send     -- set below supply_all

		-- Mobile Armor energy: missing energy per supply item (VehicleTeam.supplyEnergyItemId, 57) above what is stored.
		-- The game's own vehicle supply asks the same (DeploymentVehicleInfoController.CheckSupply).
		local function energy_short(spots)
			local need, have = {}, {}
			for _, s in ipairs(spots) do
				if is_vehicle(s) then
					pcall(function()
						local vt = s.currentTeam.vehicleTeam
						local v = vt.vehicle
						local item = vt.supplyEnergyItemId
						need[item] = (need[item] or 0) + (v.maxEnergy - v.energy) + (v.energyExrMax - v.energyExr)
						have[item] = vt.CanSupplyEnergy
					end)
				end
			end
			for item, n in pairs(need) do
				if n > (have[item] or 0) then
					return true
				end
			end
			return false
		end

		local function energy_prompt(go)
			local text = "Not enough energy. Convert resources into energy?"
			pcall(function() text = CS.Data.GetLang(290026) end)
			local convert = function() CS.CommonResExchangeItem.GetInstance():ShowVehicleEnergyExchange() end
			if not pcall(CS.CommonController.ConfirmBox, text, guarded("supply all energy", convert), guarded("supply all", go)) then
				go()
			end
		end

		local function supply_all(panel, center)
			center = center or Info.currentSelectedSpot
			if center == nil then
				return tip("Pick a heliport or Command Post first.")
			end
			local todo, spots = {}, {}
			for _, s in ipairs(reach(center)) do
				if needs_supply(s) then
					todo[#todo + 1] = s.spotAction
					spots[#spots + 1] = s
				end
			end
			if #todo == 0 then
				return tip("Nothing here needs supplies, or there isn't enough ammo and rations.")
			end
			-- too little stored energy: OK opens the conversion window, Cancel supplies with what is stored
			if energy_short(spots) then
				pcall(function() panel:Hide() end)
				return energy_prompt(function() send(panel, todo) end)
			end
			send(panel, todo)
		end

		send = function(panel, todo)
			local queue = Info.queueTeamToSupply
			queue:Clear()
			for _, a in ipairs(todo) do
				queue:Enqueue(a)
			end
			pcall(function() panel:Hide() end)
			-- Mission/undoGroupOffline first, so the supplies are one undo step (gfserver/map_undo.GROUP); either way the
			-- game's AutoSupply then sends them
			local started = false
			local function start()
				if not started then
					started = true
					Info.AutoSupply()
				end
			end
			local good = pcall(Conn.CreateConnection, GROUP_CALL, "", CS.System.Text.StringBuilder("{}"),
				guarded("supply all group", start), guarded("supply all group", start), false)
			if not good then
				start()
			end
			tip("Supplying " .. #todo .. (#todo == 1 and " unit" or " units") .. ".")
		end

		-- ------------------------------------------------------------ supply here

		-- a supply node of ours, as the game decides it (DeploymentController.CanSupply / CanSquadSupply)
		local function supply_node(spot)
			local good, yes = pcall(function()
				return CS.DeploymentController.CanSupply(spot) or CS.DeploymentController.CanSquadSupply(spot)
			end)
			return good and yes == true
		end

		-- a doll, Coalition or HOC unit of ours off a supply node, linked to a supply node of ours through two-way links
		-- whose nodes each hold one of our units (Mobile Armor neither gets it nor passes it on), that needs supply
		local function linked_supply(center)
			if center == nil or not ours(center) or is_vehicle(center) or supply_node(center) then
				return false
			end
			local good, needs = pcall(Info.CheckTeamNeedCanSupply, center.currentTeam, false)
			if not (good and needs) then
				return false
			end
			local all, routes = routes_of(center)
			local seen, todo = {[center] = true}, {center}
			while #todo > 0 do
				local s = table.remove(todo, 1)
				for _, n in ipairs(all) do
					if not seen[n] and two_way(routes, s, n) then
						seen[n] = true
						if supply_node(n) then
							return true
						elseif ours(n) and not is_vehicle(n) then
							todo[#todo + 1] = n
						end
					end
				end
			end
			return false
		end

		local function supply_here(panel, center)
			center = center or Info.currentSelectedSpot
			if not linked_supply(center) then
				return tip("This unit isn't linked to a heliport or Command Post of ours.")
			end
			local queue = Info.queueTeamToSupply
			queue:Clear()
			queue:Enqueue(center.spotAction)
			pcall(function() panel:Hide() end)
			Info.AutoSupply()
		end

		local supply_of, here_of = setmetatable({}, {__mode = "k"}), setmetatable({}, {__mode = "k"})
		local function sync(panel)
			local good, e = pcall(function()
				local source, leave = panel.buttonSupply, panel.goLeaveButton
				if source == nil or leave == nil then
					return
				end
				local copy = supply_of[panel]
				if copy == nil then
					copy = copy_beside(leave, "GFSupplyAll", "Supply all", -1, 0, guarded("supply all", function() supply_all(panel) end))
					supply_of[panel] = copy
				else
					follow(copy)
				end
				copy.go:SetActive(source.gameObject.activeSelf and leave.activeSelf)      -- where supplying is offered
				-- Supply here: off a supply node, where the game offers no supply
				local here = here_of[panel]
				if here == nil then
					here = copy_beside(leave, "GFSupplyHere", "Supply here", -1, 0, guarded("supply here", function() supply_here(panel) end))
					here_of[panel] = here
				else
					follow(here)
				end
				here.go:SetActive(not source.gameObject.activeSelf and linked_supply(Info.currentSelectedSpot))
			end)
			if not good then
				GF_MOD_ERROR("supply all button", e)
			end
		end

		-- HOC panel (DeploymentSquadInfoController): a small copy of its Resupply button (btnSupply) left of the Resupply
		-- and Retreat (btnDraw, SquadFixup/Button_Retreat) column, for the HOC the panel shows (its team controller's currentSpot): Supply all on a
		-- supply node, Supply here off one. Mobile Armor gets none: it can't swap places with an echelon.
		local Squad = CS.DeploymentSquadInfoController
		pcall(xlua.private_accessible, Squad)
		local shown = setmetatable({}, {__mode = "k"})       -- panel -> the team controller it shows
		local copies = setmetatable({}, {__mode = "k"})      -- panel -> {name -> copy}
		local SMALL = 0.55                                   -- the copy's scale

		local function shown_spot(panel)
			local team = nil
			pcall(function() team = panel.teamController end)
			team = team or shown[panel]
			local spot = nil
			pcall(function() spot = team.currentSpot end)
			return spot
		end

		-- a rect's centre, in its parent's space
		local function centre(r)
			local p, size, pv = r.anchoredPosition, r.rect, r.pivot
			return p.x + (0.5 - pv.x) * size.width, p.y + (0.5 - pv.y) * size.height
		end

		-- SMALL size, GAP left of Resupply, level with the middle of Resupply and Retreat (Resupply alone if Retreat is
		-- hidden or elsewhere)
		local function left_of_column(panel)
			return function(copy, from, rect)
				rect.localScale = U.Vector3(SMALL, SMALL, 1)
				local size, pv = from.rect, from.pivot
				local cx, cy = centre(from)
				pcall(function()
					local r = panel.btnDraw:GetComponent(typeof(U.RectTransform))
					if r.parent == from.parent and r.gameObject.activeSelf then
						local _, ry = centre(r)
						cy = (cy + ry) / 2
					end
				end)
				local w, h = size.width * SMALL, size.height * SMALL
				local left = cx - size.width / 2
				rect.anchoredPosition = U.Vector2(left - GAP - w / 2 - (0.5 - pv.x) * w, cy - (0.5 - pv.y) * h)
			end
		end

		local function place(panel, name, label, fn)
			local mine = copies[panel] or {}
			copies[panel] = mine
			local copy = mine[name]
			if copy == nil then
				copy = copy_beside(panel.btnSupply, name, label, -1, 0, guarded(name, function() fn(panel) end), left_of_column(panel))
				mine[name] = copy
			else
				follow(copy)
			end
			return copy
		end

		local function sync_squad(panel)
			local good, e = pcall(function()
				if panel.btnSupply == nil then
					return
				end
				local center = shown_spot(panel)
				local on_node = center ~= nil and supply_node(center)
				local all = place(panel, "GFSquadSupplyAll", "Supply all", function(p) supply_all(p, shown_spot(p)) end)
				local here = place(panel, "GFSquadSupplyHere", "Supply here", function(p) supply_here(p, shown_spot(p)) end)
				all.go:SetActive(on_node)
				here.go:SetActive(center ~= nil and not on_node and linked_supply(center))
			end)
			if not good then
				GF_MOD_ERROR("HOC supply buttons", e)
			end
		end

		util.hotfix_ex(Squad, 'Show', function(self, team)
			self:Show(team)
			shown[self] = team
			sync_squad(self)
		end)
		util.hotfix_ex(Squad, 'RefreshUI', function(self)
			self:RefreshUI()
			sync_squad(self)
		end)

		util.hotfix_ex(Info, 'OnClickTeam', function(self, spot)
			self:OnClickTeam(spot)
			sync(self)
		end)
		util.hotfix_ex(Info, 'RefreshFixSupplyUI', function(self)
			self:RefreshFixSupplyUI()
			sync(self)
		end)

		print("[gf-offline] map tools on")
	end)
	if not ok then
		GF_MOD_ERROR("map tools", err)
	end
end
