// Unit tests: Karma and Jasmine in a headless Chrome. `npm test` runs them once.
module.exports = function (config) {
  config.set({
    basePath: '',
    frameworks: ['jasmine', '@angular-devkit/build-angular'],
    plugins: [
      require('karma-jasmine'),
      require('karma-chrome-launcher'),
      require('karma-jasmine-html-reporter'),
      require('karma-coverage'),
      require('@angular-devkit/build-angular/plugins/karma'),
    ],
    client: {
      jasmine: { random: true },
      clearContext: false,
    },
    jasmineHtmlReporter: { suppressAll: true },
    coverageReporter: {
      dir: require('path').join(__dirname, './coverage/web'),
      subdir: '.',
      reporters: [{ type: 'html' }, { type: 'text-summary' }],
    },
    reporters: ['progress', 'kjhtml'],
    // Sound runs without a click, so that a test can record a tone.
    customLaunchers: {
      ChromeWithSound: {
        base: 'ChromeHeadless',
        flags: ['--autoplay-policy=no-user-gesture-required'],
      },
    },
    browsers: ['ChromeWithSound'],
    restartOnFileChange: true,
  });
};
