-- [gf-offline] Battle loading trace: battle_load.txt in the game folder, written again for each battle. Each loading
-- step is written as it starts ("> ") and when it returns ("< "), and the file is closed after every line, so after a
-- freeze the last line shows the step that never finished. A step called from inside the same step isn't listed
-- (hotfix_ex takes the hook off while the original runs). Later waves add their lines too; MAX_LINES a battle at most.

do
	local ok, err = pcall(function()
		local util = require 'xlua.util'
		local unpack = table.unpack or unpack
		local function pack(...)
			return {n = select("#", ...), ...}
		end
		local BC = CS.GF.Battle.BattleController
		local Dynamic = CS.GF.Battle.BattleDynamicData
		xlua.private_accessible(BC)
		local path = CS.UnityEngine.Application.dataPath .. "/../battle_load.txt"
		local MAX_LINES = 5000
		local loading, count, starting = false, 0, false

		local function write(text, mode)
			local f = io and io.open(path, mode or "ab")
			if f then
				f:write(text)
				f:close()
			else
				local w = mode == "wb" and CS.System.IO.File.CreateText(path) or CS.System.IO.File.AppendText(path)
				w:Write(text)
				w:Close()
			end
		end

		local function describe(v)
			if v == nil then
				return "nil"
			end
			local kind = type(v)
			if kind == "number" or kind == "string" or kind == "boolean" then
				return tostring(v)
			end
			local good, id = pcall(function() return v.id end)
			if good and id ~= nil then
				return tostring(id)
			end
			good, id = pcall(function() return v.gun.id end)
			if good and id ~= nil then
				return "gun " .. tostring(id)
			end
			return kind
		end

		local function line(mark, name, ...)
			if not loading or count >= MAX_LINES then
				return
			end
			count = count + 1
			local args = {}
			for i = 1, select("#", ...) do
				args[#args + 1] = describe((select(i, ...)))
			end
			pcall(write, os.date("%H:%M:%S ") .. mark .. name .. "(" .. table.concat(args, ", ") .. ")\n")
		end

		-- runs the original; an error it raises is written ("! ") and raised again
		local function run(label, f, ...)
			local out = pack(pcall(f, ...))
			if not out[1] then
				if loading and count < MAX_LINES then
					count = count + 1
					pcall(write, os.date("%H:%M:%S ") .. "! " .. label .. ": " .. tostring(out[2]) .. "\n")
				end
				error(out[2], 0)
			end
			line("< ", label)
			return unpack(out, 2, out.n)
		end

		local function trace(class, method, label, on_start)
			local good, e = pcall(util.hotfix_ex, class, method, function(self, ...)
				if on_start then
					on_start()
				end
				line("> ", label, ...)
				return run(label, function(...) return self[method](self, ...) end, ...)
			end)
			if not good then
				GF_MOD_ERROR("load trace: " .. label, e)
			end
		end

		-- static methods: no self
		local function trace_static(class, method, label)
			local good, e = pcall(util.hotfix_ex, class, method, function(...)
				line("> ", label, ...)
				return run(label, function(...) return class[method](...) end, ...)
			end)
			if not good then
				GF_MOD_ERROR("load trace: " .. label, e)
			end
		end

		local function begin(what)
			loading, count = true, 0
			pcall(write, os.date("%Y-%m-%d %H:%M:%S ") .. what .. "\n", "wb")
		end
		-- Target Practice: from the moment its battle is asked for, before the battle scene loads
		xlua.private_accessible(CS.MissionSelectionDroneTrainSettingController)
		trace(CS.MissionSelectionDroneTrainSettingController, "TargetTrainTrack", "TargetTrainTrack", function()
			begin("Target Practice battle")
			starting = true
		end)
		-- a new file for each battle, unless Target Practice just started one
		trace(BC, "Start", "BattleController.Start", function()
			if not starting then
				begin("battle loading")
			end
			starting = false
		end)
		for _, m in ipairs({"InitBattleInstancesPre", "InitBattleInstances", "CreateBattleInstances", "InitNormalBattle",
		                    "PreLoadBattleRes", "PreLoadBattleTeamRes", "PreLoadBattleCharacterSpine", "PreLoadBattleCharacterPic",
		                    "PreLoadBattleMainSkillIcon", "PreLoadBattleSkillRes", "PreLoadBattleBuffRes", "PreLoadBattleCreationRes",
		                    "CreateFriendlyCharacter", "CreateFriendlyCharacterSingle",
		                    "CreateEnemyCharacter", "CreateEnemyCharacterSingle", "CreateBackground", "InitBattleBGM"}) do
			trace(BC, m, m)
		end
		for _, m in ipairs({"PreloadSpinePrefab", "PreLoadBigPic", "OnPrefabLoaded"}) do
			trace_static(BC, m, m)
		end
		xlua.private_accessible(Dynamic)
		for _, m in ipairs({"Init", "InitNormalBattle", "CreateFriendlyCharacterManager", "InitEnemyTeamData",
		                    "CreateEnemyCharacterData"}) do
			trace_static(Dynamic, m, "BattleDynamicData." .. m)
		end
		trace(CS.GF.Battle.BattleManager, "InitBattleStarting", "BattleManager.InitBattleStarting")
	end)
	if not ok then
		GF_MOD_ERROR("load_trace", err)
	end
end
