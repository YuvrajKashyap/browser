"""Check the Windows About menu branding in the Chromium resource source."""
import os
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET

class WindowsBrandResourceTest(unittest.TestCase):
    def test_main_menu_and_extension_labels_use_product_name(self):
        source = Path(os.environ.get('BROWSR_CHROMIUM_SRC', 'E:/chromium/src'))
        if not source.is_dir():
            self.skipTest('Chromium source checkout is unavailable')
        root = ET.parse(source / 'chrome/app/chromium_strings.grd').getroot()
        names = ('IDS_APPMENU_TOOLTIP', 'IDS_APPMENU_TOOLTIP_UPDATE_AVAILABLE',
                 'IDS_APPMENU_TOOLTIP_ALERT', 'IDS_SIDE_PANEL_CUSTOMIZE_CHROME_TITLE',
                 'IDS_HISTORY_HISTORY_MENU_ITEM', 'IDS_EXTENSIONS_SHORTCUT_SCOPE_IN_CHROME')
        for name in names:
            messages = [m for m in root.iter('message') if m.get('name') == name]
            self.assertTrue(messages, name)
            for message in messages:
                text = ''.join(message.itertext())
                self.assertIn('Browsr', text, name)
                self.assertNotIn('Chromium', text, name)

    def test_profile_notification_and_app_folder_labels(self):
        source = Path(os.environ.get('BROWSR_CHROMIUM_SRC', 'E:/chromium/src'))
        if not source.is_dir():
            self.skipTest('Chromium source checkout is unavailable')
        root = ET.parse(source / 'chrome/app/chromium_strings.grd').getroot()
        names = ('IDS_WIN_NOTIFICATION_SETTINGS_CONTEXT_MENU_ITEM_NAME',
                 'IDS_PROFILE_CUSTOMIZATION_TEXT',
                 'IDS_PROFILE_CUSTOMIZATION_TITLE_V2', 'IDS_PROFILE_MENU_ADD_PROFILE',
                 'IDS_PROFILE_MENU_MANAGE_PROFILES', 'IDS_PROFILE_MENU_PROFILES_LIST_TITLE',
                 'IDS_MEDIA_STREAM_STATUS_TRAY_TEXT_AUDIO_AND_VIDEO',
                 'IDS_MEDIA_STREAM_STATUS_TRAY_TEXT_AUDIO_ONLY',
                 'IDS_MEDIA_STREAM_STATUS_TRAY_TEXT_VIDEO_ONLY')
        for name in names:
            messages = [m for m in root.iter('message') if m.get('name') == name]
            self.assertTrue(messages, name)
            for message in messages:
                text = ''.join(message.itertext())
                self.assertIn('Browsr', text, name)
                self.assertNotIn('Chromium', text, name)
        # Existing web-app shortcuts use this directory for lookup and deletion.
        folder = next(m for m in root.iter('message') if m.get('name') == 'IDS_APP_SHORTCUTS_SUBDIR_NAME')
        self.assertEqual(''.join(folder.itertext()).strip(), 'Chromium Apps')

    def test_windows_about_menu_uses_browsr_and_preserves_credits(self):
        source = Path(os.environ.get('BROWSR_CHROMIUM_SRC', 'E:/chromium/src'))
        if not source.is_dir():
            self.skipTest('Chromium source checkout is unavailable')
        root = ET.parse(source / 'chrome/app/chromium_strings.grd').getroot()
        branches = [node for node in root.iter('if') if node.get('expr') in ('use_titlecase and not is_chromeos', 'not use_titlecase and not is_chromeos')]
        self.assertEqual(len(branches), 2)
        for branch in branches:
            labels = [m for m in branch.iter('message') if m.get('name') == 'IDS_ABOUT']
            self.assertTrue(any('About &Browsr' in ''.join(m.itertext()) for m in labels))
        credits = [m for m in root.iter('message') if m.get('name') == 'IDS_ABOUT_VERSION_COMPANY_NAME']
        self.assertTrue(any('The Chromium Authors' in ''.join(m.itertext()) for m in credits))

    def test_profile_shortcut_icons_are_migrated_for_new_artwork(self):
        source = Path(os.environ.get('BROWSR_CHROMIUM_SRC', 'E:/chromium/src'))
        if not source.is_dir():
            self.skipTest('Chromium source checkout is unavailable')
        manager = (source / 'chrome/browser/profiles/profile_shortcut_manager_win.cc').read_text()
        self.assertRegex(manager, r'kCurrentProfileIconVersion\s*=\s*11\s*;')

if __name__ == '__main__': unittest.main()
