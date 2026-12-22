-- [gf-offline] Arena Breakout (campaign -73, missions 11832-11834; the client's GF.Tarkov). Only with the collab_events mod on.
-- Its fixes of the day (luapatch 3060: battle-end story, result screen, team screen, gun cards) aren't in PatchList's
-- 3081 table, so they run here.
-- The battle counts frames (RootSystem.TickOngoing) only while Time.timeScale and TimeUtil.frameTimeScale are above 0;
-- RootSystem.Pause sets both to 0 and only Unpause sets them back. Each Pause is logged with its caller; outside a pause a
-- stopped Unity clock is restarted and logged ("breakout clock").

if GF_MOD_ON("collab_events") then
	local ok, err = pcall(function()
		local util = require 'xlua.util'

		for _, name in ipairs({"BreakoutAVGController", "BreakoutPhaseBattleFinishController", "BreakoutTeamPrepareController",
		                       "BreakoutIntelligenceItem", "TarkovBattleWrapper", "BattleTarkovUIGunItem",
		                       "BattleTarkovUIUseableItem", "UIBattleMainView"}) do
			local path = "3060/" .. name
			local good, e = pcall(function()
				local src = CS.LuaUtility.GetLuaBytesFromResource(path)
				if type(src) ~= "string" then
					error("missing")
				end
				local chunk, why = load(src, "@" .. path)
				if chunk == nil then
					error(why)
				end
				chunk()
			end)
			if not good then
				GF_MOD_ERROR("breakout " .. path, e)
			end
		end

		-- the game's copy of the behaviour-tree bundle lost most tree-to-tree links (BehaviorTreeReference targets
		-- empty), so unit AI and stage scripts stopped at them. Each tree's empty links are filled as it loads; LINKS
		-- (tools/breakout_links.py): tree -> {index in its unityObjects = tree to run}. The trees are ticked by
		-- BTManager.OnFixedUpdate once per battle frame (BehaviorManager stays Manual)
-- links begin (tools/breakout_links.py)
local LINKS = {
	["enemyai_115"] = {[0] = "Tarkov/Triggers/StunCheck", [1] = "Tarkov/Scout/SearchEnemy", [2] = "Tarkov/Skills/Enemy_NormalAttack115", [3] = "Tarkov/Units/Enemies/EnemyMove"},
	["enemyai_116"] = {[0] = "Tarkov/Triggers/StunCheck", [1] = "Tarkov/Scout/SearchEnemy", [2] = "Tarkov/Skills/Enemy_NormalAttack116", [3] = "Tarkov/Units/Enemies/EnemyMove"},
	["enemyai_117"] = {[0] = "Tarkov/Triggers/StunCheck", [1] = "Tarkov/Scout/SearchEnemy", [2] = "Tarkov/Skills/Enemy_NormalAttack117", [3] = "Tarkov/Units/Enemies/EnemyMove"},
	["enemyai_118"] = {[0] = "Tarkov/Triggers/StunCheck", [1] = "Tarkov/Scout/SearchEnemy", [2] = "Tarkov/Skills/Enemy_ActiveSkill118", [3] = "Tarkov/Scout/SearchEnemy", [4] = "Tarkov/Skills/NormalAttack", [5] = "Tarkov/Units/Enemies/EnemyMove"},
	["enemyai_120"] = {[0] = "Tarkov/Triggers/StunCheck", [2] = "Tarkov/Skills/Enemy_NormalAttack120"},
	["enemyai_122"] = {[0] = "Tarkov/Triggers/StunCheck", [1] = "Tarkov/Scout/SearchEnemy", [2] = "Tarkov/Skills/Enemy_NormalAttack122", [3] = "Tarkov/Units/Enemies/EnemyMove"},
	["enemyai_123"] = {[0] = "Tarkov/Triggers/StunCheck", [1] = "Tarkov/Scout/SearchEnemy", [2] = "Tarkov/Skills/Enemy_ActiveSkill123", [3] = "Tarkov/Scout/SearchEnemy", [4] = "Tarkov/Skills/NormalAttack", [5] = "Tarkov/Units/Enemies/EnemyMove"},
	["enemyai_boss1"] = {[0] = "Tarkov/Triggers/StunCheck", [1] = "Tarkov/Scout/SearchEnemy", [3] = "Tarkov/Scout/SearchEnemy", [5] = "Tarkov/Units/Enemies/EnemyMove"},
	["enemyai_boss2"] = {[0] = "Tarkov/Triggers/StunCheck", [1] = "Tarkov/Scout/SearchEnemy", [3] = "Tarkov/Scout/SearchEnemy", [5] = "Tarkov/Units/Enemies/EnemyMove"},
	["enemyai_elite"] = {[0] = "Tarkov/Triggers/StunCheck", [1] = "Tarkov/Scout/SearchEnemy", [2] = "Tarkov/Skills/NormalAttack", [3] = "Tarkov/Units/Enemies/EnemyMove"},
	["enemyai_mobster"] = {[0] = "Tarkov/Triggers/StunCheck", [1] = "Tarkov/Scout/SearchEnemy", [3] = "Tarkov/Units/Enemies/EnemyMove"},
	["enemyai_prototype"] = {[0] = "Tarkov/Triggers/StunCheck", [1] = "Tarkov/Scout/SearchEnemy", [2] = "Tarkov/Skills/NormalAttack", [3] = "Tarkov/Units/Enemies/EnemyMove"},
	["enemyai_sg"] = {[0] = "Tarkov/Triggers/StunCheck", [1] = "Tarkov/Scout/SearchEnemySG", [3] = "Tarkov/Units/Enemies/EnemyMove_SG"},
	["enemymove"] = {[0] = "Tarkov/Scout/SearchEnemy", [1] = "Tarkov/Units/Enemies/BlockCheck"},
	["enemymove_sg"] = {[1] = "Tarkov/Units/Enemies/BlockCheck"},
	["enemy_activeskill118"] = {[0] = "Tarkov/Scout/LockonEnemy0", [1] = "Tarkov/Skills/Enemy_Shoot118"},
	["enemy_activeskill123"] = {[0] = "Tarkov/Scout/LockonRandomAll", [1] = "Tarkov/Skills/Enemy_Shoot123"},
	["enemy_activeskillboss1"] = {[0] = "Tarkov/Scout/LockonEnemy0"},
	["enemy_normalattack115"] = {[0] = "Tarkov/Scout/LockonEnemy0", [1] = "Tarkov/Skills/Enemy_Shoot115"},
	["enemy_normalattack116"] = {[0] = "Tarkov/Scout/LockonEnemy0", [1] = "Tarkov/Skills/Enemy_Shoot116"},
	["enemy_normalattack117"] = {[0] = "Tarkov/Scout/LockonEnemy0", [1] = "Tarkov/Skills/Enemy_Shoot117"},
	["enemy_normalattack120"] = {[0] = "Tarkov/Scout/LockonEnemy0", [1] = "Tarkov/Skills/Enemy_Shoot120"},
	["enemy_normalattack122"] = {[0] = "Tarkov/Scout/LockonEnemy0", [1] = "Tarkov/Skills/Enemy_Shoot122"},
	["enemy_normalattackboss"] = {[0] = "Tarkov/Scout/LockonEnemy0"},
	["enemy_normalattackmobster"] = {[0] = "Tarkov/Scout/LockonEnemy0"},
	["enemy_normalattacksg"] = {[0] = "Tarkov/Scout/LockonEnemy0"},
	["gunai_357"] = {[1] = "Tarkov/Triggers/StunCheck", [2] = "Tarkov/Skills/Skill_357", [3] = "Tarkov/Scout/SearchEnemy", [4] = "Tarkov/Skills/NormalAttack", [5] = "Tarkov/Units/Guns/GunMove"},
	["gunai_acr"] = {[1] = "Tarkov/Triggers/StunCheck", [2] = "Tarkov/Scout/SearchEnemy", [3] = "Tarkov/Skills/Skill_ACR", [4] = "Tarkov/Scout/SearchEnemy", [5] = "Tarkov/Skills/NormalAttack_ACR", [6] = "Tarkov/Units/Guns/GunMove"},
	["gunai_ak74u"] = {[1] = "Tarkov/Triggers/StunCheck", [2] = "Tarkov/Skills/Skill_AK74U", [3] = "Tarkov/Scout/SearchEnemy", [4] = "Tarkov/Skills/NormalAttack", [5] = "Tarkov/Units/Guns/GunMove"},
	["gunai_g3"] = {[1] = "Tarkov/Triggers/StunCheck", [2] = "Tarkov/Scout/SearchEnemy", [3] = "Tarkov/Skills/Skill_G3", [4] = "Tarkov/Scout/SearchEnemy", [5] = "Tarkov/Skills/NormalAttack", [6] = "Tarkov/Units/Guns/GunMove"},
	["gunai_ksg"] = {[1] = "Tarkov/Triggers/StunCheck", [2] = "Tarkov/Scout/SearchEnemySG", [3] = "Tarkov/Skills/Skill_KSG", [4] = "Tarkov/Scout/SearchEnemySG", [5] = "Tarkov/Skills/NormalAttack_KSG", [6] = "Tarkov/Units/Guns/GunMove_SG"},
	["gunai_m1"] = {[1] = "Tarkov/Triggers/StunCheck", [2] = "Tarkov/Scout/SearchEnemy", [3] = "Tarkov/Skills/Skill_M1", [4] = "Tarkov/Scout/SearchEnemy", [6] = "Tarkov/Units/Guns/GunMove"},
	["gunai_m1873"] = {[1] = "Tarkov/Triggers/StunCheck", [2] = "Tarkov/Skills/Skill_M1873", [3] = "Tarkov/Scout/SearchEnemy", [4] = "Tarkov/Skills/NormalAttack", [5] = "Tarkov/Units/Guns/GunMove"},
	["gunai_mdr"] = {[1] = "Tarkov/Triggers/StunCheck", [2] = "Tarkov/Scout/SearchEnemy", [3] = "Tarkov/Skills/NormalAttack", [4] = "Tarkov/Units/Guns/GunMove"},
	["gunai_mg338"] = {[1] = "Tarkov/Triggers/StunCheck", [2] = "Tarkov/Scout/SearchEnemy", [3] = "Tarkov/Skills/NormalAttack_MG338", [4] = "Tarkov/Units/Guns/GunMove"},
	["gunai_mg5"] = {[1] = "Tarkov/Triggers/StunCheck", [2] = "Tarkov/Scout/SearchEnemy", [3] = "Tarkov/Skills/NormalAttack_MG5", [4] = "Tarkov/Units/Guns/GunMove"},
	["gunai_mk3a1"] = {[0] = "Tarkov/Triggers/StunCheck", [2] = "Tarkov/Skills/NormalAttack_MK3A1"},
	["gunai_p90"] = {[1] = "Tarkov/Triggers/StunCheck", [2] = "Tarkov/Scout/SearchEnemy", [3] = "Tarkov/Skills/NormalAttack", [4] = "Tarkov/Units/Guns/GunMove"},
	["gunai_rpd"] = {[1] = "Tarkov/Triggers/StunCheck", [2] = "Tarkov/Scout/SearchEnemy", [3] = "Tarkov/Skills/NormalAttack_RPD", [4] = "Tarkov/Units/Guns/GunMove_RandomAttack"},
	["gunai_tt33"] = {[1] = "Tarkov/Triggers/StunCheck", [2] = "Tarkov/Skills/Skill_TT33", [3] = "Tarkov/Scout/SearchEnemy", [4] = "Tarkov/Skills/NormalAttack", [5] = "Tarkov/Units/Guns/GunMove"},
	["gunai_type4"] = {[1] = "Tarkov/Triggers/StunCheck", [2] = "Tarkov/Scout/SearchEnemy", [3] = "Tarkov/Skills/NormalAttack_Type4", [4] = "Tarkov/Units/Guns/GunMove"},
	["gunai_type97s"] = {[1] = "Tarkov/Triggers/StunCheck", [2] = "Tarkov/Scout/SearchEnemySG", [3] = "Tarkov/Skills/NormalAttack_Type97S", [4] = "Tarkov/Units/Guns/GunMove_SG"},
	["gunai_vz.61"] = {[1] = "Tarkov/Triggers/StunCheck", [2] = "Tarkov/Scout/SearchEnemy", [3] = "Tarkov/Skills/Skill_Vz.61", [4] = "Tarkov/Scout/SearchEnemy", [5] = "Tarkov/Skills/NormalAttack", [6] = "Tarkov/Units/Guns/GunMove"},
	["gunai_wz.29"] = {[1] = "Tarkov/Triggers/StunCheck", [2] = "Tarkov/Scout/SearchEnemy", [3] = "Tarkov/Skills/Skill_wz.29", [4] = "Tarkov/Scout/SearchEnemy", [6] = "Tarkov/Units/Guns/GunMove"},
	["gunmove"] = {[0] = "Tarkov/Scout/SearchEnemy", [1] = "Tarkov/Scout/SetRange"},
	["gunmove_randomattack"] = {[0] = "Tarkov/Scout/SearchEnemyAll", [1] = "Tarkov/Scout/SetRange"},
	["gunmove_sg"] = {[1] = "Tarkov/Scout/SetRange"},
	["itemskill"] = {[0] = "Tarkov/Skills/Item_Skill1", [1] = "Tarkov/Skills/Item_Skill2", [2] = "Tarkov/Skills/Item_Skill3", [3] = "Tarkov/Skills/Item_Skill4"},
	["locknear"] = {[0] = "Tarkov/Scout/SetRange"},
	["lockonenemy0"] = {[0] = "Tarkov/Scout/SetRange"},
	["lockonenemy1"] = {[0] = "Tarkov/Scout/SetRange"},
	["lockonrandomall"] = {[0] = "Tarkov/Scout/SetRange"},
	["normalattack"] = {[0] = "Tarkov/Scout/LockonEnemy0", [1] = "Tarkov/Skills/Shoot_NormalAttack"},
	["normalattack_acr"] = {[0] = "Tarkov/Scout/LockonEnemy0", [1] = "Tarkov/Skills/Shoot_ACRNormal"},
	["normalattack_ksg"] = {[0] = "Tarkov/Scout/LockonEnemy0", [1] = "Tarkov/Skills/Shoot_SGNormal"},
	["normalattack_mg338"] = {[0] = "Tarkov/Scout/LockonEnemy0", [1] = "Tarkov/Skills/Shoot_MG338"},
	["normalattack_mg5"] = {[0] = "Tarkov/Scout/LockonEnemy0", [1] = "Tarkov/Skills/Shoot_MG5"},
	["normalattack_mk3a1"] = {[0] = "Tarkov/Scout/LockonEnemy0", [1] = "Tarkov/Skills/Shoot_MK3A1"},
	["normalattack_rf"] = {[0] = "Tarkov/Scout/LockonEnemy0"},
	["normalattack_rpd"] = {[0] = "Tarkov/Scout/LockonRandomAll", [1] = "Tarkov/Skills/Shoot_MGNormal"},
	["normalattack_type4"] = {[0] = "Tarkov/Scout/LockonEnemy1", [1] = "Tarkov/Scout/LockonEnemy0", [2] = "Tarkov/Skills/Shoot_Type4", [3] = "Tarkov/Scout/LockonEnemy0"},
	["normalattack_type97s"] = {[0] = "Tarkov/Scout/LockonEnemy0", [1] = "Tarkov/Skills/Shoot_Type97S"},
	["searchenemy"] = {[0] = "Tarkov/Scout/SetRange"},
	["searchenemyall"] = {[0] = "Tarkov/Scout/SetRange"},
	["skill_acr"] = {[0] = "Tarkov/Scout/LockonEnemy0", [1] = "Tarkov/Skills/Shoot_ACRDebuff"},
	["skill_g3"] = {[0] = "Tarkov/Scout/LockonEnemy0", [1] = "Tarkov/Skills/Shoot_G3HE"},
	["skill_m1"] = {[0] = "Tarkov/Scout/LockonRandomAll", [1] = "Tarkov/Skills/Shoot_M1"},
	["skill_vz.61"] = {[0] = "Tarkov/Scout/LockonEnemy0", [1] = "Tarkov/Skills/Shoot_Vz.61"},
	["enemy_creation_1011"] = {[0] = "Tarkov/Stages/NoEnemy"},
	["enemy_creation_1012"] = {[0] = "Tarkov/Stages/NoEnemy"},
	["enemy_creation_1021"] = {[0] = "Tarkov/Stages/NoEnemy"},
	["enemy_creation_1022"] = {[0] = "Tarkov/Stages/NoEnemy"},
	["enemy_creation_1031"] = {[0] = "Tarkov/Stages/NoEnemy"},
	["enemy_creation_1032"] = {[0] = "Tarkov/Stages/NoEnemy"},
	["enemy_creation_2011"] = {[0] = "Tarkov/Stages/NoEnemy"},
	["enemy_creation_2012"] = {[0] = "Tarkov/Stages/NoEnemy"},
	["enemy_creation_2021"] = {[0] = "Tarkov/Stages/NoEnemy"},
	["enemy_creation_2022"] = {[0] = "Tarkov/Stages/NoEnemy"},
	["enemy_creation_2031"] = {[0] = "Tarkov/Stages/NoEnemy"},
	["enemy_creation_2032"] = {[0] = "Tarkov/Stages/NoEnemy"},
	["enemy_creation_2041"] = {[0] = "Tarkov/Stages/NoEnemy"},
	["enemy_creation_2042"] = {[0] = "Tarkov/Stages/NoEnemy"},
	["enemy_creation_3011"] = {[0] = "Tarkov/Stages/NoEnemy"},
	["enemy_creation_3012"] = {[0] = "Tarkov/Stages/NoEnemy"},
	["enemy_creation_3021"] = {[0] = "Tarkov/Stages/NoEnemy"},
	["enemy_creation_3022"] = {[0] = "Tarkov/Stages/NoEnemy"},
	["enemy_creation_3031"] = {[0] = "Tarkov/Stages/NoEnemy"},
	["enemy_creation_3032"] = {[0] = "Tarkov/Stages/NoEnemy"},
	["enemy_creation_3041"] = {[0] = "Tarkov/Stages/NoEnemy"},
	["enemy_creation_3042"] = {[0] = "Tarkov/Stages/NoEnemy"},
	["enemy_creation_3051"] = {[0] = "Tarkov/Stages/NoEnemy"},
	["enemy_creation_3052"] = {[0] = "Tarkov/Stages/NoEnemy"},
}
-- links end
		local BT = CS.GF.Tarkov.BTUtil
		xlua.private_accessible(CS.BehaviorDesigner.Runtime.BehaviorSource)
		local linked, made = 0, {}
		local function fill(eb, depth)
			if eb == nil or depth > 8 then
				return
			end
			local refs = LINKS[string.lower((string.gsub(eb.name, "%(Clone%)$", "")))] or {}
			local objects = eb:GetBehaviorSource().mTaskData.fieldSerializationData.unityObjects
			-- links the bundle kept point at the original tree assets, which never pass through LoadExternalBehavior:
			-- their own empty links are filled here (the Mobster's attack tree lost its target lock)
			for i = 0, objects.Count - 1 do
				local o = objects[i]
				if o ~= nil and not o:Equals(nil) and refs[i] == nil then
					pcall(fill, o, depth + 1)
				end
			end
			for i, path in pairs(refs) do
				if i < objects.Count and (objects[i] == nil or objects[i]:Equals(nil)) then
					-- one filled copy per tree, shared by every link to it (LoadExternalBehavior makes a new copy each call)
					local to = made[path]
					if to == nil or to:Equals(nil) then
						to = BT.LoadExternalBehavior(path)
						if to ~= nil then
							made[path] = to
							fill(to, depth + 1)
						end
					end
					if to == nil then
						GF_MOD_ERROR("breakout links", eb.name .. ": no tree " .. path)
					else
						objects[i] = to
						linked = linked + 1
					end
				end
			end
		end
		util.hotfix_ex(BT, 'LoadExternalBehavior', function(path)
			local eb = BT.LoadExternalBehavior(path)
			local good, e = pcall(fill, eb, 0)
			if not good then
				GF_MOD_ERROR("breakout links", tostring(path) .. ": " .. tostring(e))
			end
			return eb
		end)

		util.hotfix_ex(CS.GF.Tarkov.BattleUIManager, 'EventHandlerShowRetreat', function(self, args)
			GF_MOD_ERROR("breakout retreat", "BATTLE_CAN_RETREAT: showing the finish button")
			self:EventHandlerShowRetreat(args)
		end)

		local Root, Time, Clock = CS.GF.Tarkov.RootSystem, CS.UnityEngine.Time, CS.GF.Tarkov.TimeUtil
		local ONGOING = CS.GF.Tarkov.RootSystem.Phase.Ongoing
		local pauses, restarts = 0, 0
		local last_frame, still_since, said = -1, nil, {}

		local function state(root)
			local fts = "?"
			pcall(function() fts = tostring(Clock.frameTimeScale:AsFloat()) end)
			return "phase " .. tostring(root.phase) .. ", paused " .. tostring(root.isPause) .. ", timeScale "
				.. tostring(Time.timeScale) .. ", frameTimeScale " .. fts .. ", frame " .. tostring(Clock.frame)
		end

		util.hotfix_ex(Root, 'Pause', function(self)
			pauses = pauses + 1
			if pauses <= 8 then
				GF_MOD_ERROR("breakout clock", "paused (" .. state(self) .. ")\n" .. debug.traceback("", 2))
			end
			self:Pause()
		end)

		-- The battle bar (UIBattleMainView.InitGunList) has a card per BattleManager.ListBattleGun entry, one per
		-- formation gun at OnPreload. The player's leader MDR came twice there (bar 1x3,1x3,16x3) while the team
		-- held it once (1x3,16x3): a gun's later entries are dropped before the cards are made; each OnPreload is
		-- logged to find where the repeat comes from
		local function guns(list, stock)
			local out = {}
			for i = 0, list.Count - 1 do
				out[#out + 1] = list[i].infoId .. "x" .. list[i][stock]
			end
			return table.concat(out, ",")
		end
		local function formation()
			local text = "?"
			pcall(function() text = guns(CS.GF.Tarkov.GameDataCache.I.playerData.formationData.listGun, "stock") end)
			return text
		end
		util.hotfix_ex(CS.GF.Tarkov.BattleManager, 'OnPreload', function(self)
			local before = formation()
			self:OnPreload()
			pcall(function()
				GF_MOD_ERROR("breakout guns", "load: team " .. before .. "; bar " .. guns(self.ListBattleGun, "maxStock"))
			end)
		end)
		util.hotfix_ex(CS.GF.Tarkov.UIBattleMainView, 'InitGunList', function(self)
			local good, e = pcall(function()
				local list, seen, before = Root.instance.BattleManager.ListBattleGun, {}, nil
				local i = 0
				while i < list.Count do
					if seen[list[i].infoId] then
						before = before or guns(list, "maxStock")
						list:RemoveAt(i)
					else
						seen[list[i].infoId] = true
						i = i + 1
					end
				end
				if before ~= nil then
					GF_MOD_ERROR("breakout guns", "bar " .. before .. ": repeated gun dropped, now " .. guns(list, "maxStock"))
				end
			end)
			if not good then
				GF_MOD_ERROR("breakout guns", e)
			end
			self:InitGunList()
		end)

		-- A watch from LoadBattle (outside GF.Tarkov), each real second while the battle is on: logs the clock for the
		-- first 15 s and when it changes, and restarts a stopped Unity clock outside a pause
		util.hotfix_ex(CS.TarkovBattleWrapper, 'LoadBattle', function()
			CS.TarkovBattleWrapper.LoadBattle()
			local good, e = pcall(function()
				local go = CS.UnityEngine.GameObject("gf_breakout_watch")
				local host = go:AddComponent(typeof(CS.UnityEngine.UI.LayoutElement))
				host:StartCoroutine(util.cs_generator(function()
					local seconds, last, last_triggers = 0, nil, nil
					while CS.TarkovBattleWrapper.hasBattle or seconds < 5 do
						coroutine.yield(CS.UnityEngine.WaitForSecondsRealtime(1))
						seconds = seconds + 1
						local root = Root.instance
						local line = root == nil and "no RootSystem" or state(root)
						if root ~= nil and not root.isPause and Time.timeScale == 0 then
							Time.timeScale = 1
							line = line .. "; Unity clock restarted"
						end
						if root ~= nil then
							-- the stage triggers (behaviour trees), logged when the set changes
							local out = {}
							pcall(function()
								xlua.private_accessible(CS.GF.Tarkov.TriggerManager)
								local agents = root.TriggerManager._dictAgents
								local e = agents:GetEnumerator()
								local list = {}
								while e:MoveNext() do
									local a = e.Current.Value
									local bt = a.bt
									list[#list + 1] = a.triggerId .. (bt == nil and " no tree" or ((bt.enabled and "" or " off")
										.. (bt.gameObject.activeInHierarchy and "" or " inactive")))
								end
								table.sort(list)
								out[#out + 1] = "triggers " .. table.concat(list, ", ")
							end)
							local key = table.concat(out, " | ")
							if key ~= last_triggers then
								last_triggers = key
								pcall(function()
									local ids = CS.System.Collections.Generic["List`1[System.Int32]"]()
									root.BattleManager:GetUnitsOnField(ids)
									out[#out + 1] = "units on field " .. tostring(ids.Count)
								end)
								pcall(function() out[#out + 1] = "borderline " .. tostring(root.BattleManager.borderline:AsFloat()) end)
								out[#out + 1] = "links filled " .. tostring(linked)
								GF_MOD_ERROR("breakout trees " .. seconds .. " s", table.concat(out, " | "))
							end
						end
						if seconds % 10 == 0 and root ~= nil then
							-- every unit on the field: name, camp, lane, position, hp, move speed %, stunned
							pcall(function()
								local ids = CS.System.Collections.Generic["List`1[System.Int32]"]()
								root.BattleManager:GetUnitsOnField(ids)
								local list = {}
								for i = 0, ids.Count - 1 do
									local u = root.BattleManager:GetUnitData(ids[i])
									if u ~= nil then
										list[#list + 1] = tostring(u.name) .. " " .. tostring(u.camp) .. " L" .. tostring(u.lane:AsInt())
											.. " @" .. tostring(u.position:AsInt()) .. " hp" .. tostring(u.curHp:AsInt())
											.. " mv" .. tostring(u.moveSpeedPercentage:AsInt()) .. (u.isStun and " stun" or "")
											.. " skill " .. tostring(u.normalSkillData ~= nil)
									end
								end
								GF_MOD_ERROR("breakout units " .. seconds .. " s", table.concat(list, "; "))
							end)
						end
						if seconds == 1 and root ~= nil then
							pcall(function()
								local team, guns = {}, {}
								local list = CS.GF.Tarkov.GameDataCache.I.playerData.formationData.listGun
								for i = 0, list.Count - 1 do
									team[#team + 1] = list[i].infoId .. "x" .. list[i].stock
								end
								local battle = root.BattleManager.ListBattleGun
								for i = 0, battle.Count - 1 do
									guns[#guns + 1] = battle[i].infoId .. "x" .. battle[i].maxStock
								end
								GF_MOD_ERROR("breakout guns", "team " .. table.concat(team, ",") .. "; battle bar "
									.. table.concat(guns, ","))
							end)
						end
						local shown = string.gsub(line, ", frame %d+", "")
						if seconds <= 15 or shown ~= last then
							GF_MOD_ERROR("breakout watch " .. seconds .. " s", line)
						end
						last = shown
					end
					CS.UnityEngine.Object.Destroy(go)
				end))
			end)
			if not good then
				GF_MOD_ERROR("breakout watch", e)
			end
		end)

		util.hotfix_ex(Root, 'OnUpdate', function(self)
			self:OnUpdate()
			if self.phase ~= ONGOING then
				last_frame, still_since = -1, nil
				return
			end
			if not self.isPause and Time.timeScale == 0 then
				Time.timeScale = 1
				restarts = restarts + 1
				if restarts <= 5 then
					GF_MOD_ERROR("breakout clock", "Unity clock was stopped outside a pause; restarted (" .. state(self) .. ")")
				end
			end
			local frame, now = Clock.frame, Time.realtimeSinceStartup
			if frame ~= last_frame then
				last_frame, still_since = frame, now
				if not said.running and frame >= 30 then
					said.running = true
					GF_MOD_ERROR("breakout clock", "running (" .. state(self) .. ")")
				end
			elseif still_since ~= nil and now - still_since > 3 and not said[frame] then
				said[frame] = true
				GF_MOD_ERROR("breakout clock", "no frame for 3 s (" .. state(self) .. ")")
			end
		end)
	end)
	if not ok then
		GF_MOD_ERROR("breakout", err)
	end
end
