from gym_release.product_env import ProductEnvironment
from nemo_gym.utils import is_nemo_gym_fastapi_entrypoint

if __name__ == "__main__" or is_nemo_gym_fastapi_entrypoint(__file__):
    app = ProductEnvironment.run_webserver()
