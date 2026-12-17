-- [gf-offline] Target Practice's special targets: the ranked boss fights (mission_targettrain target_type 3) all ran
-- for a few weeks (is_time_limit 1, 2020-2024), so the list (MissionSelectionDroneTrainController.Init) skipped them and
-- filled the fourth place with a locked stand-in. Every check of the dates asks TargetTrainData.get_isTimeLimit first;
-- answering false lists them all, unlocked and without a countdown.

do
	local ok, err = pcall(function()
		xlua.hotfix(CS.TargetTrainData, 'get_isTimeLimit', function(self)
			return false
		end)
	end)
	if not ok then
		GF_MOD_ERROR("target practice special targets", err)
	end
end
