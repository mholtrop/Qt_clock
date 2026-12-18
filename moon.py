#!/usr/bin/env python3
#
#
# From NASA website:
#               https://svs.gsfc.nasa.gov/4874  (2021)
#               https://svs.gsfc.nasa.gov/5048  (2023)
#               https://svs.gsfc.nasa.gov/5415/ (2025)
#
# /*
# const moon_domain = "https://svs.gsfc.nasa.gov";
# const moon_path = "/vis/a000000/a004800/a004874/";
# const moon_year = 2021;
# const moon_febdays = 28;
# const moon_nimages = 8760;
#

# ======================================================================
# get_moon_imagenum()
#
# Initialize the frame number.  If the current date is within the year
# moon_year, the frame number is the (rounded) number of hours since the
# start of the year.  Otherwise it's 1.
# ====================================================================== */
#
# function get_moon_imagenum()
# {
#    var now = new Date();
#    var year = now.getUTCFullYear();
#    if ( year != moon_year ) {
#       moon_imagenum = 1;
#       return false;
#    }
#    var janone = Date.UTC( year, 0, 1, 0, 0, 0 );
#    moon_imagenum = 1 + Math.round(( now.getTime() - janone ) / 3600000.0 );
#    if ( moon_imagenum > moon_nimages ) moon_imagenum = moon_nimages;
#    return false;
# }
#
# The SVS site moved to assets.science.nasa.gov. The hourly frames are now at:
#   https://assets.science.nasa.gov/content/dam/science/cds/svs/a000000/a005500/a005587/
#          frames/730x730_1x1_30p.jpg/_jcr_content/items/moon.8442.jpg
# Only the 730x730 frame set is served at the new location (216x216 and the tif
# sets give 404), so we fetch that and scale it to the requested size.
# Frames are numbered 1 .. hours-in-year.
#
# The SVS id of each year's set (4874, 4955, 5048, 5187, 5415, 5587, 5691, ...) cannot be
# predicted, but the page that describes it can:
#   https://science.nasa.gov/svs/moon-phase-and-libration-<year>/
# On that page, the asset files whose names contain the year (e.g. phases_2027_fancy_1080p30.mp4)
# all live under that year's id, so for a year missing from moon_paths we look it up there.

from datetime import datetime, timezone
import calendar
import dateutil.parser as datparser

from qtpy.QtWidgets import QApplication, QWidget, QLabel
from qtpy.QtGui import QPixmap, QImage
from qtpy.QtCore import Qt, QFile, Slot, QTimer
import requests
import os
import re
from collections import Counter


class QMoon(QWidget):
    """Small widget displays today's moon."""

    moon_domain = "https://assets.science.nasa.gov/content/dam/science/cds/svs"
    # SVS visualization path for each year's "Moon Phase and Libration" set.
    moon_paths = {
        2021: "/a000000/a004800/a004874",
        2022: "/a000000/a004900/a004955",
        2023: "/a000000/a005000/a005048",
        2024: "/a000000/a005100/a005187",
        2025: "/a000000/a005400/a005415",
        2026: "/a000000/a005500/a005587",
        2027: "/a000000/a005600/a005691",
    }
    svs_page = "https://science.nasa.gov/svs/moon-phase-and-libration-{year}/"
    frames_dir = "/frames/730x730_1x1_30p.jpg/_jcr_content/items"
    source_size = 730

    def __init__(self, pos=(0, 0), parent=None, date=None, size=216, web=False, save=False, debug=0,
                 cache_dir="moon"):
        super(QMoon, self).__init__(parent)
        self.debug = debug
        self.size = size
        self.get_from_web = web
        self.save = save
        self.cache_dir = cache_dir
        self.date = date
        self.image = None
        self.pixmap = None
        self.moon_year = None
        self.moon_image_number = 1

        self.moon_paths = dict(QMoon.moon_paths)  # Per-instance copy; discovered years are added.
        self.moon = QLabel(self)
        self.moon.setGeometry(pos[0], pos[1], self.size, self.size)
        self.update()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update)
        self.timer.start(3600*1000)

    @Slot()
    def update(self):
        if self.debug > 0:
            print("Updating the Moon Phase pixmap.")
        pix = self.get_moon_image()
        if pix is None or pix.isNull():
            print("Could not get a moon image; keeping the previous one.")
            return
        self.pixmap = pix
        self.moon.setPixmap(self.pixmap)

    def get_moon_image_number(self):
        """Set self.moon_year and self.moon_image_number (1-based hour of the year).
        Returns False if no data set is known for the current year."""
        now = self.date if self.date is not None else datetime.now(timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        if self.debug:
            print(f"Using date: {now}")
        janone = datetime(now.year, 1, 1, tzinfo=timezone.utc)
        n_images = (366 if calendar.isleap(now.year) else 365) * 24
        number = 1 + round((now - janone).total_seconds() / 3600)
        self.moon_image_number = max(1, min(number, n_images))
        self.moon_year = now.year
        if self.debug:
            print(f"Moon_image_number: {self.moon_image_number}")
        return now.year in self.moon_paths or self.discover_moon_path(now.year)

    def discover_moon_path(self, year):
        """Find the SVS path for 'year' from the year's 'Moon Phase and Libration' page.
        On success, add it to self.moon_paths and return True."""
        url = self.svs_page.format(year=year)
        if self.debug:
            print(f"Looking up the moon data set for {year} at {url}")
        try:
            req = requests.get(url, timeout=30)
        except requests.RequestException as e:
            print(f"Error looking up the moon data set for {year}: {e}")
            return False
        if req.status_code != 200:
            if self.debug:
                print(f"No page for {year} (status {req.status_code}).")
            return False
        # Count the asset paths of files whose name contains the year; take the most common one.
        found = re.findall(r'cds/svs(/a\d{6}/a\d{6}/a\d{6})/[^"\'\s?)]*' + str(year), req.text)
        for path, _ in Counter(found).most_common(3):
            # Check that this set really has the frames we need.
            test_url = self.moon_domain + path + self.frames_dir + "/moon.0001.jpg"
            try:
                ok = requests.head(test_url, timeout=30).status_code == 200
            except requests.RequestException:
                ok = False
            if ok:
                if self.debug:
                    print(f"Found moon data set for {year}: {path}")
                self.moon_paths[year] = path
                return True
        print(f"Could not find the moon frames for {year} on {url}")
        return False

    def moon_url(self):
        return (self.moon_domain + self.moon_paths[self.moon_year] + self.frames_dir +
                f"/moon.{self.moon_image_number:04d}.jpg")

    def cache_file(self):
        return os.path.join(self.cache_dir, str(self.moon_year), f"moon.{self.moon_image_number:04d}.jpg")

    def get_moon_image(self):
        if not self.get_moon_image_number():
            latest = max(self.moon_paths)
            print(f"No moon data set found for {self.moon_year}; add it to QMoon.moon_paths. "
                  f"Falling back to {latest} (the phase will be wrong).")
            self.moon_year = latest

        self.image = QImage()
        moon_file = self.cache_file()
        if not self.get_from_web and os.path.exists(moon_file):
            if self.debug:
                print(f"Loading moon image from file: {moon_file}")
            self.image.load(moon_file)

        if self.image.isNull():
            url = self.moon_url()
            if self.debug:
                print(f"Getting image from url: {url}")
            try:
                req = requests.get(url, timeout=30)
            except requests.RequestException as e:
                print(f"Error fetching moon image: {e}")
                return None
            if self.debug:
                print(f"Request status code: {req.status_code}")
            if req.status_code != 200 or not self.image.loadFromData(req.content, "JPG"):
                print(f"Could not load moon image from {url} (status {req.status_code}).")
                return None
            if self.save:
                os.makedirs(os.path.dirname(moon_file), exist_ok=True)
                with open(moon_file, "wb") as f:
                    f.write(req.content)

        if self.debug:
            print("Image size: ", self.image.size())
        pix = QPixmap.fromImage(self.image)
        if pix.width() != self.size or pix.height() != self.size:
            pix = pix.scaled(self.size, self.size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        return pix


def main():
    import sys
    import argparse
    import signal

    # Call this function in your main after creating the QApplication
    def setup_interrupt_handling():
        """Setup handling of KeyboardInterrupt (Ctrl-C) for PyQt."""
        signal.signal(signal.SIGINT, _interrupt_handler)
        # Regularly run some (any) python code, so the signal handler gets a
        # chance to be executed:
        # safe_timer(50, lambda: None)

    # Define this as a global function to make sure it is not garbage
    # collected when going out of scope:
    def _interrupt_handler(signum, frame):
        """Handle KeyboardInterrupt: quit application."""
        print("You interrupted me with a control-C. ")
        QApplication.quit()


    setup_interrupt_handling()

    app = QApplication(sys.argv)

    parser = argparse.ArgumentParser("Qt based Clock program for Raspberry Pi")
    parser.add_argument("--debug", "-d", action="count", help="Increase debug level.", default=0)
    parser.add_argument("--date", "-D", type=str, help="Use specified date.", default=None)
    parser.add_argument("--style", "-S", type=str, help="Use specified style sheet.", default=None)
    parser.add_argument("--frameless", "-fl", action="store_true", help="Make a frameless window.")
    parser.add_argument("--size", "-s", type=int, help="Size of the image to display", default=216)
    parser.add_argument("--web", "-w", action="store_true", help="Always get the image from the web, ignoring the local cache.")
    parser.add_argument("--save", "-sa", action="store_true", help="Save downloaded images in the local cache (moon/<year>/).")

    args = parser.parse_args(sys.argv[1:])

    file = None
    if args.style is None:
        file = QFile("Clock.qss")
    else:
        file = QFile(args.style)

    file.open(QFile.ReadOnly)
    style_sheet = file.readAll()
    # print(style_sheet.data().decode("utf-8"))
    app.setStyleSheet(style_sheet.data().decode("utf-8"))

    if args.date is not None:
        date_check = datparser.parse(args.date, default=datetime(2000, 1, 1, tzinfo=timezone.utc))
        if args.debug > 0:
            print("Date to use: ", date_check)
    else:
        date_check = None

    moon = QMoon(size=args.size, date=date_check, debug=args.debug, web=args.web, save=args.save)
    moon.show()
    sys.exit(app.exec_())


if __name__ == '__main__':
    main()
