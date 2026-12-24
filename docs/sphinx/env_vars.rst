Environment Variables
=====================

General
-------

.. list-table::
   :header-rows: 1
   :widths: 40 60

   * - Variable
     - Description
   * - ``SCITEX_NOTIFICATION_DEFAULT_BACKEND``
     - Default notification backend (default: ``audio``)
   * - ``SCITEX_NOTIFICATION_ENV_SRC``
     - ``.env``/``.src`` file or directory loaded on import; replaces variables already set

Email
-----

.. list-table::
   :header-rows: 1
   :widths: 40 60

   * - Variable
     - Description
   * - ``SCITEX_NOTIFICATION_EMAIL_SMTP_HOST``
     - SMTP server hostname (default: ``smtp.gmail.com``)
   * - ``SCITEX_NOTIFICATION_EMAIL_SMTP_PORT``
     - SMTP server port (default: ``587``)
   * - ``SCITEX_NOTIFICATION_EMAIL_PASSWORD``
     - SMTP password or app password
   * - ``SCITEX_NOTIFICATION_EMAIL_TO``
     - Recipient email address
   * - ``SCITEX_NOTIFICATION_EMAIL_FROM``
     - Sender email address, also the SMTP login

Twilio
------

.. list-table::
   :header-rows: 1
   :widths: 40 60

   * - Variable
     - Description
   * - ``SCITEX_NOTIFICATION_TWILIO_SID``
     - Twilio Account SID
   * - ``SCITEX_NOTIFICATION_TWILIO_TOKEN``
     - Twilio Auth Token
   * - ``SCITEX_NOTIFICATION_TWILIO_FROM``
     - Twilio phone number
   * - ``SCITEX_NOTIFICATION_TWILIO_TO``
     - Destination phone number

Telegram
--------

.. list-table::
   :header-rows: 1
   :widths: 40 60

   * - Variable
     - Description
   * - ``SCITEX_NOTIFICATION_TELEGRAM_TOKEN``
     - Telegram Bot API token
   * - ``SCITEX_NOTIFICATION_TELEGRAM_CHAT_ID``
     - Target chat ID
   * - ``SCITEX_NOTIFICATION_TELEGRAM_POLLING_ENABLED``
     - ``true``: ``telegram-channel start`` also receives messages (default: ``false``)

Webhook
-------

.. list-table::
   :header-rows: 1
   :widths: 40 60

   * - Variable
     - Description
   * - ``SCITEX_NOTIFICATION_WEBHOOK_URL``
     - Webhook endpoint URL

Popups
------

.. list-table::
   :header-rows: 1
   :widths: 40 60

   * - Variable
     - Description
   * - ``SCITEX_NOTIFICATION_TIMEOUT_MATPLOTLIB``
     - Seconds the popup stays (default: ``5.0``)
   * - ``SCITEX_NOTIFICATION_TIMEOUT_PLAYWRIGHT``
     - Seconds the browser popup stays (default: ``5.0``)
