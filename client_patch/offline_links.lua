-- [gf-offline] The Event panel's web links (HomeEventController.LoadSytemNoticeWebview and LoadJPUSUrlWebView,
-- both MicaTools.OpenURL with the official site) open the project page instead.
do
	local ok, err = pcall(function()
		local page = "{{PROJECT_PAGE}}"
		xlua.private_accessible(CS.HomeEventController)
		for _, name in ipairs({'LoadSytemNoticeWebview', 'LoadJPUSUrlWebView'}) do
			xlua.hotfix(CS.HomeEventController, name, function(self)
				CS.MicaTools.OpenURL(page)
			end)
		end
	end)
	if not ok then
		GF_MOD_ERROR("event links", err)
	end
end
